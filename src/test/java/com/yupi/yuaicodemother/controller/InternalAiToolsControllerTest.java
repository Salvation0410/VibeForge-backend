package com.yupi.yuaicodemother.controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.yupi.yuaicodemother.ai.gateway.InternalAiTool;
import com.yupi.yuaicodemother.ai.gateway.InternalAiToolSchemaAssertions;
import com.yupi.yuaicodemother.ai.gateway.ToolInvocationIdempotencyService;
import com.yupi.yuaicodemother.config.AiEngineProperties;
import com.yupi.yuaicodemother.core.artifact.ArtifactPathResolver;
import com.yupi.yuaicodemother.core.artifact.ArtifactContextReader;
import com.yupi.yuaicodemother.core.artifact.ArtifactPublicationService;
import com.yupi.yuaicodemother.core.artifact.ArtifactPublishResult;
import com.yupi.yuaicodemother.core.artifact.ArtifactValidationException;
import com.yupi.yuaicodemother.core.artifact.HtmlArtifactValidator;
import com.yupi.yuaicodemother.core.artifact.MultiFileArtifactValidator;
import com.yupi.yuaicodemother.core.artifact.VueSourceSnapshotReader;
import com.yupi.yuaicodemother.core.builder.VueProjectBuilder;
import com.yupi.yuaicodemother.core.builder.VueBuildResult;
import com.yupi.yuaicodemother.enums.CodeGenTypeEnum;
import com.yupi.yuaicodemother.exception.BusinessException;
import com.yupi.yuaicodemother.exception.ErrorCode;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.lang.reflect.Modifier;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class InternalAiToolsControllerTest {
    private static final String HTML = "```html\n<!doctype html><html><head></head><body>ready</body></html>\n```";

    @TempDir
    Path tempDir;

    @Test
    void imageSearchReturnsPexelsResourcesThroughAuthenticatedGateway() {
        var controller = controller(mock(ArtifactPublicationService.class));
        var search = mock(com.yupi.yuaicodemother.image.ImageSearchTool.class);
        org.springframework.test.util.ReflectionTestUtils.setField(controller, "imageSearchTool", search);
        when(search.searchContentImages("travel")).thenReturn(java.util.List.of(
                com.yupi.yuaicodemother.image.ImageResource.builder()
                        .url("https://images.pexels.com/photos/1/test.jpg").description("景色").build()));
        var result = invokeTool(controller, "image_search", Map.of("query", "travel", "codeGenType", "VUE_PROJECT"));
        assertEquals(true, result.get("ok"));
        InternalAiToolSchemaAssertions.assertResponseValid("image_search", result);
        verify(search).searchContentImages("travel");
    }

    @Test
    void validatesHtmlAndRejectsIncidentTruncation() {
        var publisher = mock(ArtifactPublicationService.class);
        var controller = controller(publisher);
        var valid = invoke(controller, "artifact_validate", "HTML", HTML);
        InternalAiToolSchemaAssertions.assertResponseValid("artifact_validate", valid);
        assertEquals(true, valid.get("valid"));
        var invalid = invoke(controller, "artifact_validate", "HTML", "以下是代码：\n```html\n<html><body><script>${escapeText");
        InternalAiToolSchemaAssertions.assertResponseValid("artifact_validate", invalid);
        assertEquals(false, invalid.get("valid"));
        assertEquals("HTML_FORMAT_INVALID", ((Map<?, ?>) ((java.util.List<?>) invalid.get("errors")).getFirst()).get("code"));
        verifyNoInteractions(publisher);
    }

    @Test
    void publishesHtmlAndPropagatesSmokeFailure() {
        var publisher = mock(ArtifactPublicationService.class);
        var controller = controller(publisher);
        when(publisher.publishHtml(42L, "req-html", HTML, "langgraph", "STOP"))
                .thenReturn(new ArtifactPublishResult(true, "v1", Map.of("index.html", "hash")));
        var arguments = Map.<String, Object>of("codeGenType", "HTML", "artifact", HTML,
                "engine", "langgraph", "finishReason", "STOP");
        var request = new InternalAiToolsController.ToolRequest(42L, "req-html", "call-html",
                "artifact_publish", arguments);
        Map<String, Object> result = controller.invoke("Bearer test-token", request).getData();
        InternalAiToolSchemaAssertions.assertResponseValid("artifact_publish", result);
        assertEquals("v1", result.get("versionId"));
        verify(publisher).publishHtml(42L, "req-html", HTML, "langgraph", "STOP");

        when(publisher.publishHtml(42L, "req-fail", HTML, "langgraph", "STOP"))
                .thenThrow(new ArtifactValidationException("HTML_SMOKE_TEST_FAILED", "index.html", "脚本错误"));
        assertThrows(ArtifactValidationException.class, () -> controller.invoke("Bearer test-token",
                new InternalAiToolsController.ToolRequest(42L, "req-fail", "call-fail",
                        "artifact_publish", arguments)));
    }

    @Test
    void publishesArtifactWithTopLevelRequestId() {
        var publisher = mock(ArtifactPublicationService.class);
        var controller = controller(publisher);
        when(publisher.publishHtml(42L, "req-top", HTML, "langgraph", "STOP"))
                .thenReturn(new ArtifactPublishResult(true, "v1", Map.of()));
        Map<String, Object> arguments = Map.of(
                "requestId", "req-argument", "codeGenType", "HTML", "artifact", HTML,
                "engine", "langgraph", "finishReason", "STOP");

        controller.invoke("Bearer test-token", new InternalAiToolsController.ToolRequest(
                42L, "req-top", "call-publish", "artifact_publish", arguments));

        verify(publisher).publishHtml(42L, "req-top", HTML, "langgraph", "STOP");
    }

    @Test
    void keepsMultiFilePublication() {
        var publisher = mock(ArtifactPublicationService.class);
        var controller = controller(publisher);
        when(publisher.publishMultiFile(42L, "req-multi", "candidate", "langgraph", "STOP"))
                .thenReturn(new ArtifactPublishResult(true, "multi-v1", Map.of()));
        var args = Map.<String, Object>of("codeGenType", "MULTI_FILE", "artifact", "candidate",
                "engine", "langgraph", "finishReason", "STOP");
        assertEquals("multi-v1", controller.invoke("Bearer test-token", new InternalAiToolsController.ToolRequest(
                42L, "req-multi", "call-multi", "artifact_publish", args)).getData().get("versionId"));
    }

    @Test
    void rejectsBlankRequestIdBeforeIdempotencyServiceAndAction() {
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        var publisher = mock(ArtifactPublicationService.class);
        var controller = controller(publisher, mock(ArtifactPathResolver.class), idempotencyService);

        BusinessException error = assertThrows(BusinessException.class, () -> controller.invoke(
                "Bearer test-token",
                new InternalAiToolsController.ToolRequest(42L, " ", "call-1", "artifact_publish", Map.of())));

        assertEquals(ErrorCode.PARAMS_ERROR.getCode(), error.getCode());
        verifyNoInteractions(idempotencyService, publisher);
    }

    @Test
    void rejectsJsonRequestWithoutAppIdBeforeIdempotencyAndSandbox() throws Exception {
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        var resolver = mock(ArtifactPathResolver.class);
        var controller = controller(mock(ArtifactPublicationService.class), resolver, idempotencyService);
        var request = new ObjectMapper().readValue("""
                {
                  "requestId": "req-1",
                  "toolCallId": "call-1",
                  "toolName": "file_read",
                  "arguments": {"relativeFilePath": "index.html"}
                }
                """, InternalAiToolsController.ToolRequest.class);
        assertEquals(0L, request.appId());

        BusinessException error = assertThrows(BusinessException.class,
                () -> controller.invoke("Bearer test-token", request));

        assertEquals(ErrorCode.PARAMS_ERROR.getCode(), error.getCode());
        assertEquals("appId is required", error.getMessage());
        verifyNoInteractions(idempotencyService, resolver);
    }

    @ParameterizedTest
    @ValueSource(longs = {0L, -1L, -42L})
    void rejectsNonPositiveAppIdBeforeIdempotencyAndSandbox(long appId) {
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        var resolver = mock(ArtifactPathResolver.class);
        var controller = controller(mock(ArtifactPublicationService.class), resolver, idempotencyService);
        var request = new InternalAiToolsController.ToolRequest(
                appId, "req-1", "call-1", "file_read", Map.of("relativeFilePath", "index.html"));

        BusinessException error = assertThrows(BusinessException.class,
                () -> controller.invoke("Bearer test-token", request));

        assertEquals(ErrorCode.PARAMS_ERROR.getCode(), error.getCode());
        assertEquals("appId is required", error.getMessage());
        verifyNoInteractions(idempotencyService, resolver);
    }

    @Test
    void usesTopLevelAppIdForIdempotencyAndSandbox() throws Exception {
        var resolver = mock(ArtifactPathResolver.class);
        var idempotencyService = passThroughIdempotencyService();
        Files.writeString(tempDir.resolve("index.html"), "ready");
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.HTML, 42L)).thenReturn(tempDir);
        var controller = controller(mock(ArtifactPublicationService.class), resolver, idempotencyService);
        Map<String, Object> arguments = Map.of(
                "appId", 999L, "codeGenType", "HTML", "relativeFilePath", "index.html");

        var result = controller.invoke("Bearer test-token", new InternalAiToolsController.ToolRequest(
                42L, "req-1", "call-1", "file_read", arguments)).getData();

        assertEquals("ready", result.get("content"));
        verify(idempotencyService).execute(eq(42L), eq("req-1"), eq("call-1"), eq(InternalAiTool.FILE_READ),
                eq(arguments), any(ToolInvocationIdempotencyService.ToolAction.class));
        verify(resolver).resolveActiveRoot(CodeGenTypeEnum.HTML, 42L);
    }

    @Test
    void canonicalizesToolAliasBeforeIdempotencyService() {
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        when(idempotencyService.execute(anyLong(), anyString(), anyString(), any(), anyMap(), any()))
                .thenReturn(Map.of("content", "cached"));
        var controller = controller(mock(ArtifactPublicationService.class),
                mock(ArtifactPathResolver.class), idempotencyService);
        Map<String, Object> arguments = Map.of("relativeFilePath", "index.html");

        controller.invoke("Bearer test-token", new InternalAiToolsController.ToolRequest(
                42L, "req-1", "call-1", "readFile", arguments));

        verify(idempotencyService).execute(eq(42L), eq("req-1"), eq("call-1"), eq(InternalAiTool.FILE_READ),
                eq(arguments), any(ToolInvocationIdempotencyService.ToolAction.class));
    }

    @Test
    void hasNoStaticMapAndSecondControllerUsesIdempotencyService() {
        boolean hasStaticMap = java.util.Arrays.stream(InternalAiToolsController.class.getDeclaredFields())
                .anyMatch(field -> Modifier.isStatic(field.getModifiers())
                        && Map.class.isAssignableFrom(field.getType()));
        assertFalse(hasStaticMap);

        var firstService = mock(ToolInvocationIdempotencyService.class);
        var secondService = mock(ToolInvocationIdempotencyService.class);
        when(firstService.execute(anyLong(), anyString(), anyString(), any(), anyMap(), any()))
                .thenReturn(Map.of("valid", true));
        when(secondService.execute(anyLong(), anyString(), anyString(), any(), anyMap(), any()))
                .thenReturn(Map.of("valid", true));
        var request = new InternalAiToolsController.ToolRequest(
                42L, "req-shared", "call-shared", "artifact_validate", Map.of("artifact", "candidate"));

        controller(mock(ArtifactPublicationService.class), mock(ArtifactPathResolver.class), firstService)
                .invoke("Bearer test-token", request);
        controller(mock(ArtifactPublicationService.class), mock(ArtifactPathResolver.class), secondService)
                .invoke("Bearer test-token", request);

        verify(firstService).execute(eq(42L), eq("req-shared"), eq("call-shared"),
                eq(InternalAiTool.ARTIFACT_VALIDATE), anyMap(), any(ToolInvocationIdempotencyService.ToolAction.class));
        verify(secondService).execute(eq(42L), eq("req-shared"), eq("call-shared"),
                eq(InternalAiTool.ARTIFACT_VALIDATE), anyMap(), any(ToolInvocationIdempotencyService.ToolAction.class));
    }

    private Map<String, Object> invoke(InternalAiToolsController controller, String tool, String type, String artifact) {
        return controller.invoke("Bearer test-token", new InternalAiToolsController.ToolRequest(
                42L, "req-" + UUID.randomUUID(), UUID.randomUUID().toString(), tool,
                Map.of("codeGenType", type, "artifact", artifact))).getData();
    }

    @Test
    void projectBuildReturnsOnlyStructuredResultWithoutPath() {
        var builder = mock(VueProjectBuilder.class);
        var resolver = mock(ArtifactPathResolver.class);
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 42L)).thenReturn(tempDir);
        when(builder.buildProjectDetailed(tempDir.toString(), "req-build"))
                .thenReturn(VueBuildResult.failure("VUE_NPM_BUILD_FAILED", "vite failed"));
        var properties = new AiEngineProperties();
        properties.setToken("test-token");
        var controller = new InternalAiToolsController(properties, builder, resolver,
                mock(ArtifactContextReader.class), mock(ArtifactPublicationService.class),
                mock(MultiFileArtifactValidator.class), new HtmlArtifactValidator(),
                mock(VueSourceSnapshotReader.class),
                passThroughIdempotencyService());

        Map<String, Object> result = controller.invoke("Bearer test-token",
                new InternalAiToolsController.ToolRequest(42L, "req-build", "call-build",
                        "project_build", Map.of("codeGenType", "VUE_PROJECT"))).getData();

        InternalAiToolSchemaAssertions.assertResponseValid("project_build", result);
        assertEquals(Map.of(
                "built", false,
                "errorCode", "VUE_NPM_BUILD_FAILED",
                "message", "vite failed"), result);
        verify(builder).buildProjectDetailed(tempDir.toString(), "req-build");

        when(builder.buildProjectDetailed(tempDir.toString(), "req-build")).thenReturn(VueBuildResult.success());
        Map<String, Object> success = controller.invoke("Bearer test-token",
                new InternalAiToolsController.ToolRequest(42L, "req-build", "call-build-success",
                        "project_build", Map.of("codeGenType", "VUE_PROJECT"))).getData();
        InternalAiToolSchemaAssertions.assertResponseValid("project_build", success);
        assertEquals(Map.of("built", true, "errorCode", "", "message", ""), success);

        var evidence = java.util.List.of(Map.of("file", "src/App.vue", "component", "Card", "prop", "data"));
        when(builder.buildProjectDetailed(tempDir.toString(), "req-build"))
                .thenReturn(new VueBuildResult(false, "VUE_COMPONENT_CONTRACT_FAILED", "固定错误", evidence));
        Map<String, Object> failed = controller.invoke("Bearer test-token",
                new InternalAiToolsController.ToolRequest(42L, "req-build", "call-build-evidence",
                        "project_build", Map.of("codeGenType", "VUE_PROJECT"))).getData();
        InternalAiToolSchemaAssertions.assertResponseValid("project_build", failed);
        assertEquals(evidence, failed.get("componentIssues"));
    }

    @Test
    void readsArtifactContextThroughTheWorkflowOnlyTool() {
        var reader = mock(ArtifactContextReader.class);
        when(reader.read(CodeGenTypeEnum.HTML, 42L))
                .thenReturn(Map.of("exists", true, "codeGenType", "HTML", "artifact", HTML));
        var properties = new AiEngineProperties();
        properties.setToken("test-token");
        var controller = new InternalAiToolsController(properties, mock(VueProjectBuilder.class),
                mock(ArtifactPathResolver.class), reader, mock(ArtifactPublicationService.class),
                mock(MultiFileArtifactValidator.class), new HtmlArtifactValidator(),
                mock(VueSourceSnapshotReader.class),
                passThroughIdempotencyService());

        Map<String, Object> result = controller.invoke("Bearer test-token",
                new InternalAiToolsController.ToolRequest(42L, "req-context", "call-context",
                        "artifact_context", Map.of("codeGenType", "HTML"))).getData();

        InternalAiToolSchemaAssertions.assertResponseValid("artifact_context", result);
        assertEquals(true, result.get("exists"));
        assertEquals(HTML, result.get("artifact"));
        verify(reader).read(CodeGenTypeEnum.HTML, 42L);
    }

    @Test
    void rejectsArtifactContextWithoutSupportedGenerationType() {
        var reader = mock(ArtifactContextReader.class);
        var properties = new AiEngineProperties();
        properties.setToken("test-token");
        var controller = new InternalAiToolsController(properties, mock(VueProjectBuilder.class),
                mock(ArtifactPathResolver.class), reader, mock(ArtifactPublicationService.class),
                mock(MultiFileArtifactValidator.class), new HtmlArtifactValidator(),
                mock(VueSourceSnapshotReader.class),
                passThroughIdempotencyService());

        BusinessException error = assertThrows(BusinessException.class, () -> controller.invoke(
                "Bearer test-token", new InternalAiToolsController.ToolRequest(
                        42L, "req-context", "call-context", "artifact_context", Map.of())));

        assertEquals(ErrorCode.PARAMS_ERROR.getCode(), error.getCode());
        assertEquals("artifact_context requires a supported codeGenType", error.getMessage());
        verifyNoInteractions(reader);
    }

    @Test
    void fileToolsReturnResponsesMatchingTheSharedContract() throws Exception {
        var resolver = mock(ArtifactPathResolver.class);
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 42L)).thenReturn(tempDir);
        var controller = controller(mock(ArtifactPublicationService.class), resolver,
                passThroughIdempotencyService());
        Files.createDirectories(tempDir.resolve("src"));
        Files.writeString(tempDir.resolve("src/Old.vue"), "obsolete");

        Map<String, Object> dirResult = invokeTool(controller, "dir_read",
                Map.of("relativeDirPath", "", "codeGenType", "VUE_PROJECT"));
        InternalAiToolSchemaAssertions.assertResponseValid("dir_read", dirResult);

        Map<String, Object> writeResult = invokeTool(controller, "file_write", Map.of(
                "relativeFilePath", "src/App.vue", "content", "before", "codeGenType", "VUE_PROJECT"));
        InternalAiToolSchemaAssertions.assertResponseValid("file_write", writeResult);

        Map<String, Object> readResult = invokeTool(controller, "file_read",
                Map.of("relativeFilePath", "src/App.vue", "codeGenType", "VUE_PROJECT"));
        InternalAiToolSchemaAssertions.assertResponseValid("file_read", readResult);

        Map<String, Object> modifyResult = invokeTool(controller, "file_modify", Map.of(
                "relativeFilePath", "src/App.vue", "oldContent", "before", "newContent", "after",
                "codeGenType", "VUE_PROJECT"));
        InternalAiToolSchemaAssertions.assertResponseValid("file_modify", modifyResult);

        Map<String, Object> deleteResult = invokeTool(controller, "file_delete",
                Map.of("relativeFilePath", "src/Old.vue", "codeGenType", "VUE_PROJECT"));
        InternalAiToolSchemaAssertions.assertResponseValid("file_delete", deleteResult);

        assertEquals("before", readResult.get("content"));
        assertEquals("after", Files.readString(tempDir.resolve("src/App.vue")));
        assertFalse(Files.exists(tempDir.resolve("src/Old.vue")));
    }

    @Test
    void targetDigestsBypassCachedToolResults() {
        var reader = mock(VueSourceSnapshotReader.class);
        var cache = mock(ToolInvocationIdempotencyService.class);
        var controller = controller(mock(ArtifactPublicationService.class), mock(ArtifactPathResolver.class),
                mock(ArtifactContextReader.class), reader, cache);
        var paths = java.util.List.of("src/App.vue");
        var expected = InternalAiToolSchemaAssertions.validResponseExample("vue_target_digests");
        when(reader.targetDigests(42L, paths)).thenReturn(expected);
        assertEquals(expected, invokeTool(controller, "vue_target_digests",
                Map.of("codeGenType", "VUE_PROJECT", "paths", paths)));
        when(reader.replacementDigests(42L, paths, "旧", "新")).thenReturn(expected);
        assertEquals(expected, invokeTool(controller, "vue_target_digests",
                Map.of("codeGenType", "VUE_PROJECT", "paths", paths,
                        "replacement", Map.of("before", "旧", "after", "新"))));
        assertThrows(BusinessException.class, () -> invokeTool(controller, "vue_target_digests",
                Map.of("codeGenType", "VUE_PROJECT", "paths", paths, "replacement", Map.of("before", "旧"))));
        assertThrows(BusinessException.class, () -> invokeTool(controller, "vue_target_digests",
                Map.of("codeGenType", "HTML", "paths", paths)));
        verifyNoInteractions(cache);
    }

    @Test
    void readsVueSourceSnapshotWithoutCachingSourceInIdempotencyRedis() {
        var snapshotReader = mock(VueSourceSnapshotReader.class);
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        Map<String, Object> snapshot = InternalAiToolSchemaAssertions.validResponseExample("vue_source_snapshot");
        when(snapshotReader.read(42L)).thenReturn(snapshot);
        var controller = controller(mock(ArtifactPublicationService.class),
                mock(ArtifactPathResolver.class), mock(ArtifactContextReader.class),
                snapshotReader, idempotencyService);

        Map<String, Object> result = controller.invoke("Bearer test-token",
                new InternalAiToolsController.ToolRequest(
                        42L, "req-snapshot", "call-snapshot", "vue_source_snapshot",
                        Map.of("codeGenType", "VUE_PROJECT"))).getData();

        assertEquals(snapshot, result);
        InternalAiToolSchemaAssertions.assertResponseValid("vue_source_snapshot", result);
        verify(snapshotReader).read(42L);
        verifyNoInteractions(idempotencyService);
    }

    @Test
    void rejectsVueSourceSnapshotForNonVueGenerationTypeBeforeReadingOrCaching() {
        var snapshotReader = mock(VueSourceSnapshotReader.class);
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        var controller = controller(mock(ArtifactPublicationService.class),
                mock(ArtifactPathResolver.class), mock(ArtifactContextReader.class),
                snapshotReader, idempotencyService);

        BusinessException error = assertThrows(BusinessException.class, () -> controller.invoke(
                "Bearer test-token", new InternalAiToolsController.ToolRequest(
                        42L, "req-snapshot", "call-snapshot", "vue_source_snapshot",
                        Map.of("codeGenType", "HTML"))));

        assertEquals(ErrorCode.PARAMS_ERROR.getCode(), error.getCode());
        assertEquals("vue_source_snapshot requires VUE_PROJECT", error.getMessage());
        verifyNoInteractions(snapshotReader, idempotencyService);
    }

    @Test
    void rejectsVueSourceSnapshotArgumentsOutsideSharedContractBeforeReadingOrCaching() {
        var snapshotReader = mock(VueSourceSnapshotReader.class);
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        var controller = controller(mock(ArtifactPublicationService.class),
                mock(ArtifactPathResolver.class), mock(ArtifactContextReader.class),
                snapshotReader, idempotencyService);

        BusinessException error = assertThrows(BusinessException.class, () -> controller.invoke(
                "Bearer test-token", new InternalAiToolsController.ToolRequest(
                        42L, "req-snapshot", "call-snapshot", "vue_source_snapshot",
                        Map.of("codeGenType", "VUE_PROJECT", "relativeFilePath", "src/App.vue"))));

        assertEquals(ErrorCode.PARAMS_ERROR.getCode(), error.getCode());
        assertEquals("vue_source_snapshot accepts only codeGenType", error.getMessage());
        verifyNoInteractions(snapshotReader, idempotencyService);
    }

    @Test
    void authenticatesVueSourceSnapshotBeforeReadingOrCaching() {
        var snapshotReader = mock(VueSourceSnapshotReader.class);
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        var controller = controller(mock(ArtifactPublicationService.class),
                mock(ArtifactPathResolver.class), mock(ArtifactContextReader.class),
                snapshotReader, idempotencyService);

        BusinessException error = assertThrows(BusinessException.class, () -> controller.invoke(
                "Bearer wrong-token", new InternalAiToolsController.ToolRequest(
                        42L, "req-snapshot", "call-snapshot", "vue_source_snapshot",
                        Map.of("codeGenType", "VUE_PROJECT"))));

        assertEquals(ErrorCode.NO_AUTH_ERROR.getCode(), error.getCode());
        assertEquals("Invalid internal bearer token", error.getMessage());
        verifyNoInteractions(snapshotReader, idempotencyService);
    }

    private Map<String, Object> invokeTool(
            InternalAiToolsController controller, String toolName, Map<String, Object> arguments) {
        return controller.invoke("Bearer test-token", new InternalAiToolsController.ToolRequest(
                42L, "req-" + UUID.randomUUID(), UUID.randomUUID().toString(), toolName, arguments)).getData();
    }

    private InternalAiToolsController controller(ArtifactPublicationService publisher) {
        return controller(publisher, mock(ArtifactPathResolver.class), passThroughIdempotencyService());
    }

    private InternalAiToolsController controller(
            ArtifactPublicationService publisher,
            ArtifactPathResolver resolver,
            ToolInvocationIdempotencyService idempotencyService) {
        return controller(publisher, resolver, mock(ArtifactContextReader.class),
                mock(VueSourceSnapshotReader.class), idempotencyService);
    }

    private InternalAiToolsController controller(
            ArtifactPublicationService publisher,
            ArtifactPathResolver resolver,
            ArtifactContextReader contextReader,
            VueSourceSnapshotReader snapshotReader,
            ToolInvocationIdempotencyService idempotencyService) {
        var properties = new AiEngineProperties();
        properties.setToken("test-token");
        return new InternalAiToolsController(properties, mock(VueProjectBuilder.class), resolver,
                contextReader, publisher, mock(MultiFileArtifactValidator.class), new HtmlArtifactValidator(),
                snapshotReader, idempotencyService);
    }

    private ToolInvocationIdempotencyService passThroughIdempotencyService() {
        var service = mock(ToolInvocationIdempotencyService.class);
        when(service.execute(anyLong(), anyString(), anyString(), any(), anyMap(), any()))
                .thenAnswer(invocation -> invocation.<ToolInvocationIdempotencyService.ToolAction>getArgument(5).execute());
        return service;
    }

    @ParameterizedTest
    @ValueSource(strings = {"file_write", "file_modify", "file_delete"})
    void rejectsMutatingToolsForMultiFileReleases(String toolName) {
        ArtifactPathResolver resolver = mock(ArtifactPathResolver.class);
        var controller = controller(mock(ArtifactPublicationService.class), resolver, passThroughIdempotencyService());
        Map<String, Object> arguments = new HashMap<>();
        arguments.put("codeGenType", "MULTI_FILE");
        arguments.put("relativeFilePath", "style.css");
        arguments.put("content", "tampered");
        arguments.put("oldContent", "before");
        arguments.put("newContent", "after");

        BusinessException error = assertThrows(BusinessException.class, () -> controller.invoke(
                "Bearer test-token",
                new InternalAiToolsController.ToolRequest(42L, "req-1", UUID.randomUUID().toString(),
                        toolName, arguments)));

        assertEquals(ErrorCode.PARAMS_ERROR.getCode(), error.getCode());
        assertEquals("MULTI_FILE_RELEASE_IMMUTABLE", error.getMessage());
        verifyNoInteractions(resolver);
    }

    @Test
    void rejectsUnsupportedModelToolName() {
        var idempotencyService = mock(ToolInvocationIdempotencyService.class);
        var controller = controller(mock(ArtifactPublicationService.class),
                mock(ArtifactPathResolver.class), idempotencyService);
        var request = new InternalAiToolsController.ToolRequest(
                42L, "req-1", UUID.randomUUID().toString(), "search_reference", Map.of("q", "layout"));

        BusinessException error = assertThrows(BusinessException.class,
                () -> controller.invoke("Bearer test-token", request));

        assertEquals(ErrorCode.PARAMS_ERROR.getCode(), error.getCode());
        assertEquals("Unsupported tool: search_reference", error.getMessage());
        verifyNoInteractions(idempotencyService);
    }

    @Test
    void readsMissingVueRootAsEmptyWithoutCreatingDirectory() {
        var resolver = mock(ArtifactPathResolver.class);
        Path root = tempDir.resolve("vue_project_42");
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 42L)).thenReturn(root);
        var controller = controller(mock(ArtifactPublicationService.class), resolver, passThroughIdempotencyService());

        for (String relative : java.util.List.of("", ".")) {
            var result = invokeTool(controller, "dir_read",
                    Map.of("codeGenType", "VUE_PROJECT", "relativeDirPath", relative));
            InternalAiToolSchemaAssertions.assertResponseValid("dir_read", result);
            assertEquals(java.util.List.of(), result.get("entries"));
        }
        assertFalse(Files.exists(root));
    }

    @Test
    void stillRejectsMissingSubdirectoryAndRootFile() throws Exception {
        var resolver = mock(ArtifactPathResolver.class);
        Path root = tempDir.resolve("vue_project_42");
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 42L)).thenReturn(root);
        var controller = controller(mock(ArtifactPublicationService.class), resolver, passThroughIdempotencyService());

        assertThrows(BusinessException.class, () -> invokeTool(controller, "dir_read",
                Map.of("codeGenType", "VUE_PROJECT", "relativeDirPath", "src")));
        Files.writeString(root, "not a directory");
        assertThrows(BusinessException.class, () -> invokeTool(controller, "dir_read",
                Map.of("codeGenType", "VUE_PROJECT", "relativeDirPath", "")));
    }

    @Test
    void listsExistingVueFilesAndRejectsTraversal() throws Exception {
        var resolver = mock(ArtifactPathResolver.class);
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 42L)).thenReturn(tempDir);
        var controller = controller(mock(ArtifactPublicationService.class), resolver, passThroughIdempotencyService());
        Files.createDirectories(tempDir.resolve("src"));
        Files.writeString(tempDir.resolve("src/App.vue"), "<template>ready</template>");
        Files.writeString(tempDir.resolve("package.json"), "{}");

        var result = invokeTool(controller, "dir_read",
                Map.of("codeGenType", "VUE_PROJECT", "relativeDirPath", ""));
        assertEquals(java.util.List.of("package.json", Path.of("src", "App.vue").toString()), result.get("entries"));
        BusinessException error = assertThrows(BusinessException.class, () -> invokeTool(controller, "dir_read",
                Map.of("codeGenType", "VUE_PROJECT", "relativeDirPath", "../outside")));
        assertEquals(ErrorCode.NO_AUTH_ERROR.getCode(), error.getCode());
    }

    @ParameterizedTest
    @ValueSource(strings = {"HTML", "MULTI_FILE"})
    void doesNotTreatMissingPublishedRootAsEmptyVueProject(String type) {
        var resolver = mock(ArtifactPathResolver.class);
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.valueOf(type), 42L))
                .thenReturn(tempDir.resolve("missing"));
        var controller = controller(mock(ArtifactPublicationService.class), resolver, passThroughIdempotencyService());

        assertThrows(BusinessException.class, () -> invokeTool(controller, "dir_read",
                Map.of("codeGenType", type, "relativeDirPath", "")));
    }

    @Test
    void patchPreflightRejectsUnsafeOrExtraArgumentsBeforeCache() {
        var resolver = mock(ArtifactPathResolver.class);
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 42L)).thenReturn(tempDir);
        var cache = mock(ToolInvocationIdempotencyService.class);
        var controller = controller(mock(ArtifactPublicationService.class), resolver, cache);
        for (var args : java.util.List.of(
                Map.<String, Object>of("codeGenType", "HTML", "candidates", java.util.List.of()),
                Map.<String, Object>of("codeGenType", "VUE_PROJECT", "candidates", java.util.List.of(Map.of("path", "../outside.vue", "content", "<template/>"))),
                Map.<String, Object>of("codeGenType", "VUE_PROJECT", "candidates", java.util.List.of(Map.of("path", "src/App.vue", "content", "x", "extra", true))))) {
            assertThrows(BusinessException.class, () -> invokeTool(controller, "vue_patch_validate", args));
        }
        verifyNoInteractions(cache);
    }
}
