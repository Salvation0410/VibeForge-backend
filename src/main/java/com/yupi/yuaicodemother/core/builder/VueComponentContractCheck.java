package com.yupi.yuaicodemother.core.builder;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

/** 可信脚本通过现有命令执行边界运行，检查器原始输出不进入日志或公共错误。 */
final class VueComponentContractCheck {
    private static final Logger log = LoggerFactory.getLogger(VueComponentContractCheck.class);
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .enable(JsonParser.Feature.STRICT_DUPLICATE_DETECTION);

    static VueBuildResult verify(File directory, VueProjectBuilder.CommandRunner runner) throws InterruptedException {
        return verify(directory, runner, "");
    }

    static VueBuildResult verifyAnchors(File directory, VueProjectBuilder.CommandRunner runner) throws InterruptedException {
        return verify(directory, runner, "--anchors");
    }

    static VueBuildResult verifyEvents(File directory, VueProjectBuilder.CommandRunner runner) throws InterruptedException {
        return verify(directory, runner, "--events");
    }

    static VueBuildResult inspectSource(File directory, VueProjectBuilder.CommandRunner runner, boolean exports)
            throws InterruptedException {
        return verify(directory, runner, exports ? "--exports" : "--ids");
    }

    private static VueBuildResult unavailable(String mode) {
        return switch (mode) {
            case "--anchors" -> VueAnchorCheck.unavailable();
            case "--events" -> VueEventCheck.unavailable();
            case "--ids", "--exports" -> VueBuildResult.failure("VUE_SOURCE_CHECK_UNAVAILABLE", "Vue 源码检查不可用");
            default -> unavailable();
        };
    }

    private static VueBuildResult verify(File directory, VueProjectBuilder.CommandRunner runner, String mode) throws InterruptedException {
        Path script = null;
        try (var resource = VueComponentContractCheck.class.getResourceAsStream("/vue/component-contract-check.cjs")) {
            if (resource == null) return unavailable(mode);
            script = Files.createTempFile("vue-component-contract-", ".cjs");
            Files.copy(resource, script, java.nio.file.StandardCopyOption.REPLACE_EXISTING);
            // Node 直接接收参数，不经 cmd 拼接；中断及进程树清理由原 CommandRunner 负责。
            var command = new ArrayList<>(List.of("node", script.toString(), directory.getAbsolutePath()));
            if (!mode.isEmpty()) command.add(mode);
            var output = runner.run(directory, command, 15);
            if (!output.succeeded() || output.stdout().length() > 8000 || !output.stderr().isBlank()) {
                return unavailable(mode);
            }
            return switch (mode) {
                case "--anchors" -> VueAnchorCheck.parse(output.stdout());
                case "--events" -> VueEventCheck.parse(output.stdout());
                case "--ids", "--exports" -> parseSource(output.stdout(), mode);
                default -> parse(output.stdout());
            };
        } catch (InterruptedException exception) {
            throw exception;
        } catch (Exception exception) {
            return unavailable(mode);
        } finally {
            if (script != null) {
                try { Files.deleteIfExists(script); }
                catch (Exception ignored) { log.warn("Vue 组件检查临时脚本清理失败"); }
            }
        }
    }

    static VueBuildResult parseSource(String output, String mode) {
        try {
            JsonNode root = JSON.readTree(output);
            if (!root.isObject() || !root.path("version").isIntegralNumber()
                    || !root.path("version").canConvertToInt()
                    || !root.path("issues").isArray() || root.path("issues").size() > 4) return unavailable(mode);
            int version = root.path("version").intValue();
            String coverage = "";
            if (version == 1 && root.size() == 2) {
                // 旧调用者仍可返回仅证据协议，不能为其伪造覆盖计数。
            } else if (version == 2 && mode.equals("--ids") && root.size() == 6) {
                int checked = count(root, "checkedNodes");
                int skipped = count(root, "skippedSubtrees");
                if (!root.path("truncated").isBoolean()) return unavailable(mode);
                boolean truncated = root.path("truncated").booleanValue();
                String reason = root.path("reason").textValue();
                if (!List.of("NONE", "UNSUPPORTED_BOOTSTRAP", "INCOMPLETE", "NO_APP_TEMPLATE", "SCAN_LIMIT").contains(reason)
                        || truncated != List.of("INCOMPLETE", "SCAN_LIMIT").contains(reason)) return unavailable(mode);
                // 完全跳过入口或不完整文件输入不得同时宣称已扫描节点或提供重复证据。
                if (List.of("UNSUPPORTED_BOOTSTRAP", "INCOMPLETE", "NO_APP_TEMPLATE").contains(reason)
                        && (checked != 0 || skipped != 0 || !root.path("issues").isEmpty())) return unavailable(mode);
                coverage = "Vue 重复ID有限扫描 checkedNodes=" + checked + " skippedSubtrees=" + skipped
                        + " truncated=" + truncated + " reason=" + reason + "；并非完整页面或浏览器验收";
                log.info("Vue 重复ID检查 completed checkedNodes={} skippedSubtrees={} truncated={} reason={}",
                        checked, skipped, truncated, reason);
            } else return unavailable(mode);
            var issues = new ArrayList<Map<String, String>>();
            boolean exports = mode.equals("--exports");
            for (JsonNode issue : root.path("issues")) {
                if (!issue.isObject() || issue.size() != 3) return unavailable(mode);
                String file = issue.path("file").textValue();
                String related = issue.path("relatedFile").textValue();
                String symbol = issue.path("symbol").textValue();
                if (!sourcePath(file, ".vue") || !sourcePath(related, exports ? ".js" : ".vue")
                        || symbol == null || !symbol.matches(exports ? "[$A-Za-z_][$A-Za-z_0-9]{0,79}" : "[A-Za-z][A-Za-z0-9_-]{0,79}")) {
                    return unavailable(mode);
                }
                Map<String, String> item = Map.of("file", file, "relatedFile", related, "symbol", symbol);
                if (issues.contains(item)) return unavailable(mode);
                issues.add(item);
            }
            if (issues.isEmpty()) return new VueBuildResult(true, "", coverage);
            return new VueBuildResult(false, exports ? "VUE_NPM_BUILD_FAILED" : "VUE_DUPLICATE_ID",
                    exports ? "本地 Vue 具名导入缺少导出" : "Vue 模板存在同时渲染的重复字面 ID", List.of(), issues);
        } catch (Exception ignored) {
            return unavailable(mode);
        }
    }

    private static boolean sourcePath(String value, String suffix) {
        return value != null && value.length() <= 180 && value.endsWith(suffix)
                && value.matches("[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*")
                && Arrays.stream(value.split("/")).noneMatch(part -> part.equals(".") || part.equals(".."));
    }

    static VueBuildResult parse(String output) {
        try {
            JsonNode result = JSON.readTree(output);
            if (result == null || !result.isObject() || !result.path("version").isIntegralNumber() || !result.path("version").canConvertToInt()
                    || result.path("version").intValue() != 1 || !result.path("status").isTextual()) return unavailable();
            if (result.size() != 8 || !result.path("truncated").isBoolean()) return unavailable();
            for (String key : List.of("checkedComponents", "checkedUsages", "skippedFiles", "skippedUsages")) count(result, key);
            JsonNode issues = result.path("issues");
            if (!issues.isArray() || issues.size() > 4) return unavailable();
            String status = result.path("status").textValue();
            if (status.equals("ok") && issues.isEmpty()) {
                // 只记录统计，不把路径、源码或异常内容当作诊断日志。
                log.info("Vue 组件检查 completed checkedComponents={} checkedUsages={} skippedFiles={} skippedUsages={} truncated={}",
                        count(result, "checkedComponents"), count(result, "checkedUsages"),
                        count(result, "skippedFiles"), count(result, "skippedUsages"), result.path("truncated").asBoolean(true));
                return new VueBuildResult(true, "", "Vue 必填属性检查未发现阻断问题；仅覆盖静态可解析组件，并非完整功能验收");
            }
            if (!status.equals("failed") || issues.isEmpty()) return unavailable();
            List<String> details = new ArrayList<>();
            List<Map<String, String>> evidence = new ArrayList<>();
            for (JsonNode issue : issues) {
                if (!issue.isObject() || issue.size() != 3) return unavailable();
                String file = field(issue, "file", 180);
                String component = field(issue, "component", 80);
                String prop = field(issue, "prop", 80);
                if (file.startsWith("/") || file.contains("\\") || file.contains(":")
                        || Arrays.stream(file.split("/", -1)).anyMatch(part -> part.isEmpty() || part.equals(".") || part.equals(".."))
                        || !file.endsWith(".vue") || !component.matches("[$A-Za-z_][\\w$-]{0,79}")
                        || !prop.matches("[$A-Za-z_][\\w$-]{0,79}")) return unavailable();
                details.add(file + " -> " + component + "." + prop);
                evidence.add(Map.of("file", file, "component", component, "prop", prop));
            }
            return new VueBuildResult(false, "VUE_COMPONENT_CONTRACT_FAILED",
                    "本地组件缺少显式必填属性：" + String.join("；", details), evidence);
        } catch (Exception exception) {
            return unavailable();
        }
    }

    private static String field(JsonNode node, String key, int limit) {
        JsonNode value = node.path(key);
        if (!value.isTextual() || value.textValue().isBlank() || value.textValue().length() > limit
                || value.textValue().chars().anyMatch(Character::isISOControl)) throw new IllegalArgumentException();
        return value.textValue();
    }

    private static int count(JsonNode node, String key) {
        JsonNode value = node.path(key);
        if (!value.isIntegralNumber() || !value.canConvertToInt() || value.intValue() < 0 || value.intValue() > 20000) throw new IllegalArgumentException();
        return value.intValue();
    }

    private static VueBuildResult unavailable() {
        return VueBuildResult.failure("VUE_COMPONENT_CHECK_UNAVAILABLE", "Vue 组件契约检查不可用，请检查 Node、Vue compiler 或检查器执行环境");
    }
}
