"""依赖证据只保存已确认的完整源码，角色排序不承担语义验证。"""

from copy import deepcopy

import pytest

from ai_service.models.vue_context import is_complete_file_read
from ai_service.models.vue_dependencies import (
    ordered_pending_files,
    record_dependency_sources,
)


@pytest.fixture
def dependency_sources():
    # 固定真实字段形状，防止把 value 擅改为 sales、把数量误当数组或改写事件载荷。
    return {
        "src/data/dashboard.ts": (
            "export const series = [{ month: '一月', value: 12800 }];\n"
            "export const ranking = [{ name: '茶具', sales: 230 }];\n"
            "export const summary = { items: 12 };\n"
            "export const products = [{ id: 'p-1', name: '茶杯', stock: 8 }];\n"
        ),
        "src/components/ProductCard.vue": (
            "<script setup>\n"
            "defineProps({ product: { type: Object, required: true } });\n"
            "const emit = defineEmits(['select-id', 'select-product']);\n"
            "</script>\n"
            "<template>\n"
            "  <button @click=\"emit('select-id', product.id)\">按编号选择</button>\n"
            "  <button @click=\"emit('select-product', product)\">按对象选择</button>\n"
            "</template>\n"
        ),
        "src/views/Dashboard.vue": (
            "<script setup>\n"
            "import { series, ranking, summary, products } from '../data/dashboard';\n"
            "import ProductCard from '../components/ProductCard.vue';\n"
            "function selectId(id) { return id; }\n"
            "function selectProduct({ id, stock }) { return { id, stock }; }\n"
            "</script>\n"
            "<template>\n"
            "  <p>{{ series[0].value }} / {{ ranking[0].sales }} / {{ summary.items }}</p>\n"
            "  <ProductCard v-for=\"product in products\" :key=\"product.id\"\n"
            "    :product=\"product\" @select-id=\"selectId\" @select-product=\"selectProduct\" />\n"
            "</template>\n"
        ),
    }


def entry(content="old", origin="file_write", call_id="old-call"):
    return {"content": content, "origin": origin, "toolCallId": call_id}


def write(sources, path, content, call_id="write-call"):
    return record_dependency_sources(
        sources, "file_write", {"relativeFilePath": path, "content": content},
        {"ok": True}, call_id,
    )


@pytest.mark.parametrize("tool", ["file_write", "file_read"])
def test_fixed_field_type_and_event_sources_are_preserved_verbatim(dependency_sources, tool):
    sources = {}
    for index, (path, content) in enumerate(dependency_sources.items()):
        arguments = {"relativeFilePath": path}
        result = {"ok": True}
        if tool == "file_write":
            arguments["content"] = content
        else:
            result["content"] = content
        sources = record_dependency_sources(sources, tool, arguments, result, str(index))

    assert sources == {
        path: entry(content, tool, str(index))
        for index, (path, content) in enumerate(dependency_sources.items())
    }


def test_write_uses_confirmed_argument_source_instead_of_result_echo():
    result = record_dependency_sources(
        {}, "file_write", {"relativeFilePath": "src/data.ts", "content": "export const items = 12;"},
        {"ok": True, "content": "untrusted echo"}, "confirmed",
    )
    assert result == {"src/data.ts": entry("export const items = 12;", call_id="confirmed")}


@pytest.mark.parametrize("ok", [False, None, 0, 1, "true", "false"])
def test_write_requires_literal_true_and_invalidates_existing_source(ok):
    sources = {"src/data.ts": entry(), "src/keep.js": entry("keep")}
    original = deepcopy(sources)
    result = record_dependency_sources(
        sources, "file_write", {"relativeFilePath": "src/data.ts", "content": "new"}, {"ok": ok}, "bad",
    )
    assert result == {"src/keep.js": entry("keep")}
    assert sources == original


@pytest.mark.parametrize("arguments,result", [
    ({"content": "new"}, {}),
    ({}, {"ok": True}),
    ({"content": None}, {"ok": True}),
    ({"content": 123}, {"ok": True}),
    ({"content": ["new"]}, {"ok": True}),
    ({}, {"ok": True, "content": "result cannot replace missing argument"}),
])
def test_unknown_or_missing_write_content_invalidates(arguments, result):
    actual = record_dependency_sources(
        {"src/data.ts": entry()}, "file_write",
        {"relativeFilePath": "src/data.ts", **arguments}, result, "unknown",
    )
    assert actual == {}


@pytest.mark.parametrize("result", [
    {"content": "complete"},
    {"content": "complete", "ok": True},
    {"content": ""},
    {"content": "complete", "ok": False},
    {"content": "complete", "ok": None},
    {"content": "complete", "ok": 1},
    {"content": "complete", "ok": 0},
    {"content": "complete", "ok": "true"},
    {},
    {"ok": True},
    {"content": None},
    {"content": 123},
    {"content": "partial", "truncated": True},
    {"content": "partial", "truncated": False},
    {"content": "partial", "contextOmitted": True},
    {"content": "partial", "totalChars": 99},
    {"content": "partial", "error": "unknown"},
])
def test_read_completeness_matches_existing_contract_and_invalidates_other_results(result):
    arguments = {"relativeFilePath": "src/data.ts"}
    original = deepcopy(result)
    actual = record_dependency_sources(
        {"src/data.ts": entry()}, "file_read", arguments, result, "read-call",
    )
    complete = is_complete_file_read({"tool": "file_read", "arguments": arguments, "result": result})
    assert actual == ({"src/data.ts": entry(result["content"], "file_read", "read-call")} if complete else {})
    assert result == original


@pytest.mark.parametrize("tool", ["file_modify", "file_delete"])
@pytest.mark.parametrize("result", [{"ok": True}, {"ok": False}, {}, {"content": "new"}])
def test_modify_and_delete_always_invalidate_only_target(tool, result):
    sources = {"src/data.ts": entry(), "src/keep.js": entry("keep")}
    actual = record_dependency_sources(
        sources, tool, {"relativeFilePath": "src/data.ts", "content": "new"}, result, "change",
    )
    assert actual == {"src/keep.js": entry("keep")}
    assert "src/data.ts" in sources


@pytest.mark.parametrize("tool", ["directory_read", "directory_create", "image_search", "project_build", "unknown"])
def test_other_tools_do_not_add_or_invalidate_sources(tool):
    sources = {"src/data.ts": entry()}
    actual = record_dependency_sources(
        sources, tool, {"relativeFilePath": "src/data.ts", "content": "new"}, {"ok": True}, "other",
    )
    assert actual == sources
    assert actual is not sources


@pytest.mark.parametrize("path", [
    "src/App.vue", "src/data.js", "src/lib/data.mjs", "src/types/data.ts", "src/组件/卡片.vue",
])
@pytest.mark.parametrize("tool", ["file_write", "file_read"])
def test_accepts_only_supported_source_kinds_under_src(path, tool):
    actual = record_dependency_sources(
        {}, tool, {"relativeFilePath": path, "content": "完整源码"},
        {"ok": True, "content": "完整源码"}, "source",
    )
    assert actual == {path: entry("完整源码", tool, "source")}


@pytest.mark.parametrize("path", [
    "", None, 123, "App.vue", "src2/App.vue", "public/App.vue", "package.json",
    "src/styles.css", "src/logo.svg", "src/config.json", "src/Page.jsx", "src/Page.tsx",
    "../src/App.vue", "src/../App.vue", "src/components/../../App.vue",
    "/src/App.vue", "//server/src/App.vue", "D:/src/App.vue", "src/data:secret.ts",
    "src\\App.vue", "src/components\\Card.vue",
])
@pytest.mark.parametrize("tool", ["file_write", "file_read"])
def test_rejects_unsafe_and_unsupported_paths_without_disturbing_valid_sources(path, tool):
    sources = {"src/keep.ts": entry("keep")}
    actual = record_dependency_sources(
        sources, tool, {"relativeFilePath": path, "content": "bad"},
        {"ok": True, "content": "bad"}, "unsafe",
    )
    assert actual == sources


@pytest.mark.parametrize("tool", ["file_write", "file_read"])
@pytest.mark.parametrize("content", ["", "x" * 12000, "中" * 12000, "😀" * 12000],
                         ids=["empty", "ascii-limit", "cjk-limit", "utf8-byte-limit"])
def test_accepts_complete_source_at_character_and_utf8_limits(tool, content):
    assert len(content) <= 12000
    assert len(content.encode("utf-8")) <= 48000
    actual = record_dependency_sources(
        {}, tool, {"relativeFilePath": "src/data.ts", "content": content},
        {"ok": True, "content": content}, "limit",
    )
    assert actual == {"src/data.ts": entry(content, tool, "limit")}


@pytest.mark.parametrize("tool", ["file_write", "file_read"])
@pytest.mark.parametrize("content", ["x" * 12001, "中" * 12001, "😀" * 12001],
                         ids=["ascii-overflow", "cjk-overflow", "utf8-overflow"])
def test_oversized_source_invalidates_whole_file_without_retaining_prefix(tool, content):
    actual = record_dependency_sources(
        {"src/data.ts": entry(), "src/keep.js": entry("keep")}, tool,
        {"relativeFilePath": "src/data.ts", "content": content},
        {"ok": True, "content": content}, "oversized",
    )
    assert actual == {"src/keep.js": entry("keep")}


def test_file_count_limit_evicts_oldest_whole_source():
    sources = {}
    for index in range(24):
        sources = write(sources, f"src/data{index}.ts", str(index))
    assert len(sources) == 24
    actual = write(sources, "src/new.ts", "new")
    assert list(actual) == [f"src/data{index}.ts" for index in range(1, 24)] + ["src/new.ts"]
    assert len(sources) == 24 and "src/data0.ts" in sources


def test_total_character_limit_is_inclusive_and_evicts_whole_files():
    sources = {f"src/data{index}.ts": entry("中" * 12000) for index in range(5)}
    actual = write({}, "src/data0.ts", "中" * 12000)
    for index in range(1, 5):
        actual = write(actual, f"src/data{index}.ts", "中" * 12000)
    assert list(actual) == list(sources)
    assert all(item["content"] == "中" * 12000 for item in actual.values())
    assert sum(len(item["content"]) for item in actual.values()) == 60000
    actual = write(actual, "src/new.ts", "x")
    assert list(actual) == [f"src/data{index}.ts" for index in range(1, 5)] + ["src/new.ts"]
    assert all(len(actual[f"src/data{index}.ts"]["content"]) == 12000 for index in range(1, 5))


def test_total_limit_can_evict_multiple_small_oldest_files():
    sources = {
        "src/old1.ts": entry("a" * 1000), "src/old2.ts": entry("b" * 1000),
        **{f"src/large{index}.ts": entry("c" * 12000) for index in range(4)},
        "src/tail.ts": entry("d" * 10000),
    }
    actual = write(sources, "src/new.ts", "e" * 2000)
    assert list(actual) == [f"src/large{index}.ts" for index in range(4)] + ["src/tail.ts", "src/new.ts"]
    assert sum(len(item["content"]) for item in actual.values()) == 60000


@pytest.mark.parametrize("tool", ["file_write", "file_read"])
def test_updating_existing_path_moves_it_to_end_before_eviction(tool):
    sources = {f"src/data{index}.ts": entry(str(index)) for index in range(24)}
    actual = record_dependency_sources(
        sources, tool, {"relativeFilePath": "src/data0.ts", "content": "updated"},
        {"ok": True, "content": "updated"}, "refresh",
    )
    assert len(actual) == 24
    assert list(actual)[-1] == "src/data0.ts"
    assert actual["src/data0.ts"] == entry("updated", tool, "refresh")
    actual = write(actual, "src/new.ts", "new")
    assert "src/data0.ts" in actual and "src/data1.ts" not in actual


def test_replacement_subtracts_previous_size_before_applying_total_limit():
    sources = {f"src/data{index}.ts": entry("a" * 12000) for index in range(5)}
    actual = write(sources, "src/data0.ts", "b" * 12000)
    assert len(actual) == 5
    assert list(actual) == [f"src/data{index}.ts" for index in range(1, 5)] + ["src/data0.ts"]
    assert actual["src/data0.ts"]["content"] == "b" * 12000


def test_return_value_and_nested_entries_are_independent_of_all_inputs():
    sources = {"src/keep.ts": entry("keep")}
    arguments = {"relativeFilePath": "src/new.ts", "content": "new"}
    result = {"ok": True}
    originals = deepcopy((sources, arguments, result))
    actual = record_dependency_sources(sources, "file_write", arguments, result, "new")
    assert (sources, arguments, result) == originals
    assert actual is not sources
    assert actual["src/keep.ts"] is not sources["src/keep.ts"]
    actual["src/keep.ts"]["content"] = "changed in return"
    actual["src/new.ts"]["origin"] = "changed in return"
    assert (sources, arguments, result) == originals


def test_pending_files_sort_by_roles_and_preserve_order_within_each_role():
    paths = [
        "src/main.ts", "src/App.vue", "src/pages/Orders.vue", "src/components/ZCard.vue",
        "src/data/z.ts", "vite.config.ts", "src/views/Dashboard.vue", "src/lib/a.mjs",
        "src/components/ACard.vue", "src/style.css", "src/main.js", "src/data/a.js", "package.json",
    ]
    original = paths.copy()
    actual = ordered_pending_files(paths)
    assert actual == [
        "vite.config.ts", "src/style.css", "package.json",
        "src/data/z.ts", "src/lib/a.mjs", "src/data/a.js",
        "src/components/ZCard.vue", "src/components/ACard.vue",
        "src/pages/Orders.vue", "src/views/Dashboard.vue", "src/App.vue",
        "src/main.ts", "src/main.js",
    ]
    assert paths == original
    assert actual is not paths


def test_pending_role_matching_uses_directories_and_exact_entry_paths():
    paths = [
        "src/main.ts", "src/components/App.vue", "src/pages/nested/Detail.vue",
        "src/App.vue", "src/preview.vue", "src/domain/main.ts", "src/views-model.ts",
    ]
    assert ordered_pending_files(paths) == [
        "src/domain/main.ts", "src/views-model.ts", "src/components/App.vue", "src/preview.vue",
        "src/pages/nested/Detail.vue", "src/App.vue", "src/main.ts",
    ]


@pytest.mark.parametrize("paths", [
    [], ["src/App.vue"],
    ["src/data/z.ts", "src/data/a.ts", "src/data/z.ts"],
    ["README.md", "../outside.ts", "unknown.ext", "src/style.css"],
])
def test_pending_sort_keeps_duplicates_unknown_paths_and_stable_role_order(paths):
    # 排序只是建议，不去重或拒绝未知路径，也不尝试猜测导入拓扑。
    original = paths.copy()
    actual = ordered_pending_files(paths)
    assert actual == paths
    assert paths == original
    assert actual is not paths
