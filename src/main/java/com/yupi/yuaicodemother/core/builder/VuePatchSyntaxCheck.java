package com.yupi.yuaicodemother.core.builder;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** 仅解析候选内容；编译器自由文本不跨边界，临时文件不落入生成工程。 */
final class VuePatchSyntaxCheck {
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .enable(JsonParser.Feature.STRICT_DUPLICATE_DETECTION);

    static Map<String, Object> unavailable() {
        return Map.of("version", 1, "status", "unavailable", "issues", List.of());
    }

    static Map<String, Object> verify(File directory, VueProjectBuilder.CommandRunner runner,
            List<Map<String, String>> candidates) throws InterruptedException {
        Path script = null, input = null;
        try (var resource = VuePatchSyntaxCheck.class.getResourceAsStream("/vue/component-contract-check.cjs")) {
            if (resource == null) return unavailable();
            script = Files.createTempFile("vue-patch-check-", ".cjs");
            input = Files.createTempFile("vue-patch-input-", ".json");
            Files.copy(resource, script, java.nio.file.StandardCopyOption.REPLACE_EXISTING);
            Files.writeString(input, JSON.writeValueAsString(candidates));
            var output = runner.run(directory, List.of("node", script.toString(), directory.getAbsolutePath(),
                    "--syntax", input.toString()), 15);
            if (!output.succeeded() || output.stdout().length() > 4000 || !output.stderr().isBlank()) return unavailable();
            return parse(output.stdout(), candidates);
        } catch (InterruptedException interrupted) {
            throw interrupted;
        } catch (Exception ignored) {
            return unavailable();
        } finally {
            // 清理失败不覆盖原始检查/取消结果；不记录候选、路径或编译错误正文。
            for (Path temporary : new Path[] {script, input}) {
                if (temporary != null) try { Files.deleteIfExists(temporary); } catch (Exception ignored) { }
            }
        }
    }

    static Map<String, Object> parse(String output, List<Map<String, String>> candidates) {
        try {
            JsonNode root = JSON.readTree(output);
            if (!root.isObject() || root.size() != 3 || !root.path("version").isInt() || root.path("version").intValue() != 1
                    || !root.path("issues").isArray() || root.path("issues").size() > 4) return unavailable();
            String status = root.path("status").textValue();
            if (!Set.of("ok", "failed").contains(status == null ? "" : status)) return unavailable();
            var issues = new ArrayList<Map<String, Object>>();
            for (JsonNode issue : root.path("issues")) {
                String file = issue.path("file").textValue(), kind = issue.path("kind").textValue();
                if (!issue.isObject() || issue.size() != 4 || candidates.stream().noneMatch(c -> c.get("path").equals(file))
                        || !Set.of("SFC", "SCRIPT", "TEMPLATE", "STYLE").contains(kind == null ? "" : kind)) return unavailable();
                for (String key : List.of("line", "column")) {
                    if (!issue.path(key).isInt() || issue.path(key).intValue() < 1 || issue.path(key).intValue() > 12001) return unavailable();
                }
                issues.add(Map.of("file", file, "kind", kind, "line", issue.path("line").intValue(),
                        "column", issue.path("column").intValue()));
            }
            if (status.equals("ok") != issues.isEmpty()) return unavailable();
            return Map.of("version", 1, "status", status, "issues", issues);
        } catch (Exception ignored) { return unavailable(); }
    }
}
