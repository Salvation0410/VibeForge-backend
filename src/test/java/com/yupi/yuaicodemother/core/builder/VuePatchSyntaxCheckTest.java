package com.yupi.yuaicodemother.core.builder;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.ArrayList;
import static org.junit.jupiter.api.Assertions.*;

class VuePatchSyntaxCheckTest {
    @TempDir Path directory;
    private final List<Map<String, String>> candidates = List.of(Map.of("path", "src/App.vue", "content", "<template/>"));
    private static final String OK = "{\"version\":1,\"status\":\"ok\",\"issues\":[]}";

    @Test void cleansTemporaryInputsWithoutMutatingSource() throws Exception {
        var paths = new ArrayList<Path>();
        Path source = directory.resolve("App.vue");
        Files.writeString(source, "<template></bad>");
        var result = VuePatchSyntaxCheck.verify(directory.toFile(), (cwd, command, timeout) -> {
            paths.add(Path.of(command.get(1))); paths.add(Path.of(command.get(4)));
            assertEquals("--syntax", command.get(3));
            assertTrue(Files.readString(paths.get(1)).contains("<template/>"));
            return new VueProjectBuilder.CommandResult(0, OK, "");
        }, candidates);
        assertEquals("ok", result.get("status"));
        assertEquals("<template></bad>", Files.readString(source));
        assertTrue(paths.stream().allMatch(Files::notExists));
    }

    @Test void rejectsMalformedOrUntrustedDiagnostics() {
        for (String output : List.of(OK + "{}", OK.replace("1", "1.0"),
                "{\"version\":1,\"status\":\"failed\",\"issues\":[]}",
                "{\"version\":1,\"status\":\"failed\",\"issues\":[{\"file\":\"outside.vue\",\"kind\":\"SFC\",\"line\":1,\"column\":1}]}")) {
            assertEquals("unavailable", VuePatchSyntaxCheck.parse(output, candidates).get("status"));
        }
    }

    @Test void interruptionPropagatesAndCleansInputs() {
        var paths = new ArrayList<Path>();
        assertThrows(InterruptedException.class, () -> VuePatchSyntaxCheck.verify(directory.toFile(), (cwd, command, timeout) -> {
            paths.add(Path.of(command.get(1))); paths.add(Path.of(command.get(4)));
            throw new InterruptedException();
        }, candidates));
        assertTrue(paths.stream().allMatch(Files::notExists));
    }

    @Test void runtimeFailureIsNotSyntaxFailure() throws Exception {
        assertEquals("unavailable", VuePatchSyntaxCheck.verify(directory.toFile(), (cwd, command, timeout) ->
                new VueProjectBuilder.CommandResult(1, OK, ""), candidates).get("status"));
    }
}
