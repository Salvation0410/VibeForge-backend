package com.yupi.yuaicodemother.core.artifact;

import com.yupi.yuaicodemother.enums.CodeGenTypeEnum;
import com.yupi.yuaicodemother.exception.BusinessException;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.io.TempDir;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class VueSourceSnapshotReaderTest {

    @TempDir
    Path tempDir;

    @AfterEach
    void removeTestLinkBeforeTarget() throws IOException {
        // Windows 下先删除目标会留下悬空链接，导致 JUnit 无法清空临时目录。
        Path link = tempDir.resolve("src/Linked.vue");
        if (Files.isSymbolicLink(link)) Files.delete(link);
    }

    @Test
    void replacementProjectsAllOccurrencesWithoutChangingOriginal() throws Exception {
        var reader = reader(tempDir);
        String name = "src/a.js";
        write(name, "旧 旧\r\n");
        write("src/b.js", "新 新\r\n");
        var paths = List.of(name, "src/b.js");
        var projected = files(reader.replacementDigests(42L, paths, "旧", "新"));
        var original = files(reader.targetDigests(42L, paths));
        assertEquals(original.get(0).get("sha256"), projected.get(0).get("sha256"));
        for (var item : projected) {
            assertEquals(original.get(1).get("sha256"), item.get("expectedSha256"));
        }
        assertEquals("旧 旧\r\n", Files.readString(tempDir.resolve(name)));
        assertThrows(BusinessException.class, () -> reader.replacementDigests(42L, paths, "甲", "乙"));
        assertThrows(BusinessException.class, () -> reader.replacementDigests(42L, paths, "旧", "旧新"));
        write(name, "旧".repeat(7000));
        assertThrows(BusinessException.class, () -> reader.replacementDigests(42L, paths, "旧", "新版"));
    }

    @Test
    void digestsTrackCompleteCurrentFilesOnly() throws Exception {
        var reader = reader(tempDir);
        String name = "src/a.js";
        write(name, "abc");
        assertEquals(Map.of("files", List.of(Map.of("path", name, "sha256",
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"))),
                reader.targetDigests(42L, List.of(name)));
        write(name, "x".repeat(12001));
        assertThrows(BusinessException.class, () -> reader.targetDigests(42L, List.of(name)));
        for (var paths : List.of(List.of(name, name), List.of("src/../a.js"), List.of("src/.env"),
                List.of("src/dist/a.js"), List.of("src/b.js"), List.of(), java.util.Collections.nCopies(49, name))) {
            assertThrows(BusinessException.class, () -> reader.targetDigests(42L, paths));
        }
    }

    @Test
    void returnsOnlyEligibleSourcesInStablePriorityOrder() throws Exception {
        write("package.json", "{}");
        write("src/main.ts", "main");
        write("src/App.vue", "app");
        write("src/components/ZCard.vue", "card");
        write("node_modules/pkg/index.js", "dependency");
        write("dist/app.js", "bundle");
        write("build/app.js", "build");
        write(".git/config", "git");
        write("src/.private/Secret.vue", "secret");
        write(".env", "secret");
        write("package-lock.json", "lock");
        write("pnpm-lock.yaml", "lock");
        write("yarn.lock", "lock");
        Files.write(tempDir.resolve("image.png"), new byte[]{0, 1, 2});
        createSymbolicLinkIfSupported(tempDir.resolve("src/Linked.vue"), tempDir.resolve("src/App.vue"));

        Map<String, Object> snapshot = reader(tempDir).read(42L);

        assertEquals(List.of("package.json", "src/main.ts", "src/App.vue", "src/components/ZCard.vue"),
                files(snapshot).stream().map(file -> file.get("path")).toList());
        assertEquals(4, snapshot.get("eligibleFileCount"));
        assertEquals(4, snapshot.get("includedFileCount"));
        assertEquals(0, snapshot.get("omittedFileCount"));
        assertEquals(false, snapshot.get("truncated"));
        files(snapshot).forEach(file -> assertEquals(Set.of("path", "content", "truncated"), file.keySet()));
    }

    @Test
    void excludesDirectoryAndLockFileNamesCaseInsensitively() throws Exception {
        write("src/App.vue", "app");
        write("Node_Modules/pkg/index.js", "dependency");
        write("DIST/app.js", "bundle");
        write("BUILD/app.js", "build");
        write("PACKAGE-LOCK.JSON", "lock");
        write("PNPM-LOCK.YAML", "lock");
        write("YARN.LOCK", "lock");

        Map<String, Object> snapshot = reader(tempDir).read(42L);

        assertEquals(List.of("src/App.vue"), files(snapshot).stream().map(file -> file.get("path")).toList());
        assertEquals(1, snapshot.get("eligibleFileCount"));
    }

    @Test
    void rejectsMoreThanTwentyThousandVisitedProjectEntries() {
        VueSourceSnapshotReader.EntryBudget budget = new VueSourceSnapshotReader.EntryBudget();
        for (int index = 0; index < VueSourceSnapshotReader.MAX_VISITED_ENTRIES; index++) budget.consume();

        BusinessException error = assertThrows(BusinessException.class, budget::consume);

        assertEquals("VUE_SOURCE_SNAPSHOT_READ_FAILED: too many project entries", error.getMessage());
    }

    @Test
    void traversalBudgetCountsDirectoriesAndUnrelatedFiles() throws Exception {
        Files.createDirectories(tempDir.resolve("assets"));
        Files.write(tempDir.resolve("assets/image.png"), new byte[]{1, 2, 3});
        write("src/App.vue", "app");
        VueSourceSnapshotReader reader = reader(tempDir);
        VueSourceSnapshotReader.EntryBudget budget = new VueSourceSnapshotReader.EntryBudget(2);

        BusinessException error = assertThrows(BusinessException.class,
                () -> reader.collectEligiblePaths(tempDir, budget));

        assertEquals("VUE_SOURCE_SNAPSHOT_READ_FAILED: too many project entries", error.getMessage());
    }

    @Test
    void limitsSnapshotToBestTwentyFourFilesWithoutReadingOmittedCandidate() throws Exception {
        for (int index = 0; index < 24; index++) {
            write("src/file-%02d.ts".formatted(index), "export default " + index);
        }
        Files.write(tempDir.resolve("src/file-24.ts"), new byte[]{(byte) 0xC3, (byte) 0x28});

        Map<String, Object> snapshot = reader(tempDir).read(42L);

        assertEquals(25, snapshot.get("eligibleFileCount"));
        assertEquals(24, snapshot.get("includedFileCount"));
        assertEquals(1, snapshot.get("omittedFileCount"));
        assertEquals(true, snapshot.get("truncated"));
        assertEquals(24, files(snapshot).size());
    }

    @Test
    void truncatesSingleFileWithinPerFileBudget() throws Exception {
        String original = "head-" + "x".repeat(VueSourceSnapshotReader.MAX_FILE_CHARS) + "-tail";
        write("src/App.vue", original);

        Map<String, Object> snapshot = reader(tempDir).read(42L);
        Map<String, Object> file = files(snapshot).getFirst();
        String content = (String) file.get("content");

        assertEquals(VueSourceSnapshotReader.MAX_FILE_CHARS, content.length());
        assertTrue(content.contains(VueSourceSnapshotReader.TRUNCATION_MARKER));
        assertTrue(content.startsWith("head-"));
        assertTrue(content.endsWith("-tail"));
        assertEquals(true, file.get("truncated"));
        assertEquals(true, snapshot.get("truncated"));
    }

    @Test
    void truncatesWithoutSplittingUtf16SurrogatePairs() throws Exception {
        int retained = VueSourceSnapshotReader.MAX_FILE_CHARS - VueSourceSnapshotReader.TRUNCATION_MARKER.length();
        int headChars = (retained + 1) / 2;
        String original = "a".repeat(headChars - 1) + "😀" + "b".repeat(7_000) + "-tail😀";
        write("src/App.vue", original);

        String content = (String) files(reader(tempDir).read(42L)).getFirst().get("content");

        assertTrue(content.length() <= VueSourceSnapshotReader.MAX_FILE_CHARS);
        assertTrue(content.contains(VueSourceSnapshotReader.TRUNCATION_MARKER));
        assertTrue(content.endsWith("-tail😀"));
        assertFalse(hasUnpairedSurrogate(content));
    }

    @Test
    void rejectsSourceFileLargerThanOneMibibyte() throws Exception {
        Path file = tempDir.resolve("src/TooLarge.ts");
        Files.createDirectories(file.getParent());
        Files.write(file, new byte[VueSourceSnapshotReader.MAX_SOURCE_FILE_BYTES + 1]);

        BusinessException error = assertThrows(BusinessException.class, () -> reader(tempDir).read(42L));

        assertTrue(error.getMessage().startsWith("VUE_SOURCE_SNAPSHOT_READ_FAILED"));
        assertTrue(error.getMessage().contains("source file too large"));
    }

    @Test
    void failsWhenNulAppearsInTheMiddleOfSourceUnderLimit() throws Exception {
        Path file = tempDir.resolve("src/Nul.ts");
        Files.createDirectories(file.getParent());
        byte[] content = "a".repeat(20_000).getBytes(StandardCharsets.UTF_8);
        content[10_000] = 0;
        Files.write(file, content);

        BusinessException error = assertThrows(BusinessException.class, () -> reader(tempDir).read(42L));

        assertTrue(error.getMessage().startsWith("VUE_SOURCE_SNAPSHOT_READ_FAILED"));
    }

    @Test
    void failsWhenMalformedUtf8AppearsInTheMiddleOfSourceUnderLimit() throws Exception {
        Path file = tempDir.resolve("src/Malformed.ts");
        Files.createDirectories(file.getParent());
        byte[] content = "a".repeat(20_000).getBytes(StandardCharsets.UTF_8);
        content[10_000] = (byte) 0xC3;
        content[10_001] = (byte) 0x28;
        Files.write(file, content);

        BusinessException error = assertThrows(BusinessException.class, () -> reader(tempDir).read(42L));

        assertTrue(error.getMessage().startsWith("VUE_SOURCE_SNAPSHOT_READ_FAILED"));
    }

    @Test
    void rejectsMoreThanTenThousandEligibleCandidates() {
        VueSourceSnapshotReader.CandidateCollector collector = new VueSourceSnapshotReader.CandidateCollector();
        for (int index = 0; index < VueSourceSnapshotReader.MAX_ELIGIBLE_FILES; index++) {
            collector.add(Path.of("src/file-%05d.ts".formatted(index)));
        }

        BusinessException error = assertThrows(BusinessException.class,
                () -> collector.add(Path.of("src/overflow.ts")));

        assertEquals("VUE_SOURCE_SNAPSHOT_READ_FAILED: too many eligible files", error.getMessage());
    }

    @Test
    void candidateCollectorLetsLateHighPriorityEntriesReplaceLowPriorityOnes() {
        VueSourceSnapshotReader.CandidateCollector collector = new VueSourceSnapshotReader.CandidateCollector();
        for (int index = 0; index < VueSourceSnapshotReader.MAX_FILES; index++) {
            collector.add(Path.of("src/components/Z%02d.vue".formatted(index)));
        }

        collector.add(Path.of("src/main.ts"));
        collector.add(Path.of("package.json"));

        assertEquals("package.json", portable(collector.selectedPaths().get(0)));
        assertEquals("src/main.ts", portable(collector.selectedPaths().get(1)));
        assertEquals(VueSourceSnapshotReader.MAX_FILES, collector.selectedPaths().size());
        assertFalse(collector.selectedPaths().contains(Path.of("src/components/Z23.vue")));
    }

    @Test
    void fixedTailBufferReturnsLastCharactersInOriginalOrder() {
        VueSourceSnapshotReader.CharRingBuffer buffer = new VueSourceSnapshotReader.CharRingBuffer(5);

        "0123456789".chars().forEach(value -> buffer.append((char) value));

        assertEquals("56789", buffer.content());
    }

    @Test
    void decodesUtf8CharacterSplitAcrossReadBufferBoundary() throws Exception {
        byte[] prefix = "a".repeat(8_191).getBytes(StandardCharsets.UTF_8);
        byte[] emoji = "😀".getBytes(StandardCharsets.UTF_8);
        byte[] bytes = new byte[prefix.length + emoji.length + 4];
        System.arraycopy(prefix, 0, bytes, 0, prefix.length);
        System.arraycopy(emoji, 0, bytes, prefix.length, emoji.length);
        System.arraycopy("tail".getBytes(StandardCharsets.UTF_8), 0, bytes, prefix.length + emoji.length, 4);
        Path file = tempDir.resolve("src/Boundary.ts");
        Files.createDirectories(file.getParent());
        Files.write(file, bytes);

        String content = (String) files(reader(tempDir).read(42L)).getFirst().get("content");

        assertTrue(content.contains("😀tail"));
        assertFalse(hasUnpairedSurrogate(content));
    }

    @Test
    void rejectsIncompleteUtf8SequenceAtEndOfFile() throws Exception {
        Path file = tempDir.resolve("src/Incomplete.ts");
        Files.createDirectories(file.getParent());
        byte[] prefix = "valid".getBytes(StandardCharsets.UTF_8);
        byte[] bytes = java.util.Arrays.copyOf(prefix, prefix.length + 2);
        bytes[prefix.length] = (byte) 0xF0;
        bytes[prefix.length + 1] = (byte) 0x9F;
        Files.write(file, bytes);

        BusinessException error = assertThrows(BusinessException.class, () -> reader(tempDir).read(42L));

        assertTrue(error.getMessage().startsWith("VUE_SOURCE_SNAPSHOT_READ_FAILED"));
    }

    @Test
    void excludesRealSymbolicLinksWithoutFollowingThem() throws Exception {
        write("src/App.vue", "<template />");
        Path link = tempDir.resolve("src/Linked.vue");
        boolean created = createSymbolicLinkIfSupported(link, tempDir.resolve("src/App.vue"));
        Assumptions.assumeTrue(created, "当前系统不允许创建符号链接");
        assertThrows(BusinessException.class,
                () -> reader(tempDir).targetDigests(42L, List.of("src/Linked.vue")));

        Map<String, Object> snapshot = reader(tempDir).read(42L);

        assertEquals(List.of("src/App.vue"), files(snapshot).stream().map(file -> file.get("path")).toList());
        assertEquals(1, snapshot.get("eligibleFileCount"));
    }

    @Test
    void enforcesTotalContentBudgetAndReportsAccurateMetadata() throws Exception {
        for (int index = 0; index < 6; index++) {
            write("src/file-%02d.ts".formatted(index), String.valueOf(index).repeat(11_000));
        }

        Map<String, Object> snapshot = reader(tempDir).read(42L);
        List<Map<String, Object>> files = files(snapshot);
        int totalChars = files.stream().mapToInt(file -> ((String) file.get("content")).length()).sum();

        assertTrue(totalChars <= VueSourceSnapshotReader.MAX_TOTAL_CHARS);
        assertEquals(6, snapshot.get("eligibleFileCount"));
        assertEquals(files.size(), snapshot.get("includedFileCount"));
        assertEquals(6 - files.size(), snapshot.get("omittedFileCount"));
        assertEquals(true, snapshot.get("truncated"));
        assertTrue(files.stream().anyMatch(file -> Boolean.TRUE.equals(file.get("truncated")))
                || (int) snapshot.get("omittedFileCount") > 0);
    }

    @Test
    void includesSmallFileThatFitsWhenRemainingBudgetCannotHoldTruncationMarker() throws Exception {
        for (int index = 0; index < 4; index++) {
            write("src/file-%02d.ts".formatted(index), String.valueOf(index).repeat(12_000));
        }
        write("src/file-04.ts", "e".repeat(11_985));
        write("src/file-05.ts", "small-file");

        Map<String, Object> snapshot = reader(tempDir).read(42L);
        List<Map<String, Object>> files = files(snapshot);
        int totalChars = files.stream().mapToInt(file -> ((String) file.get("content")).length()).sum();

        assertEquals(6, snapshot.get("eligibleFileCount"));
        assertEquals(6, snapshot.get("includedFileCount"));
        assertEquals(0, snapshot.get("omittedFileCount"));
        assertEquals(false, snapshot.get("truncated"));
        assertEquals("small-file", files.getLast().get("content"));
        assertEquals(59_995, totalChars);
    }

    @Test
    void reportsMissingAndEmptyProjectsWithStableErrors() throws Exception {
        Path missing = tempDir.resolve("missing");
        BusinessException missingError = assertThrows(BusinessException.class, () -> reader(missing).read(42L));
        assertTrue(missingError.getMessage().startsWith("VUE_SOURCE_SNAPSHOT_MISSING"));

        Path empty = tempDir.resolve("empty");
        Files.createDirectories(empty);
        writeAt(empty, "image.png", "not source");
        BusinessException emptyError = assertThrows(BusinessException.class, () -> reader(empty).read(42L));
        assertTrue(emptyError.getMessage().startsWith("VUE_SOURCE_SNAPSHOT_EMPTY"));
        assertFalse(missingError.getMessage().contains(missing.toString()));
        assertFalse(emptyError.getMessage().contains(empty.toString()));
    }

    @Test
    void failsWholeSnapshotOnMalformedUtf8InsteadOfReturningPartialContent() throws Exception {
        write("src/Good.vue", "<template />");
        Path malformed = tempDir.resolve("src/ZBroken.ts");
        Files.write(malformed, new byte[]{(byte) 0xC3, (byte) 0x28});

        BusinessException error = assertThrows(BusinessException.class, () -> reader(tempDir).read(42L));

        assertTrue(error.getMessage().startsWith("VUE_SOURCE_SNAPSHOT_READ_FAILED"));
        assertFalse(error.getMessage().contains(tempDir.toString()));
        assertFalse(error.getMessage().contains(malformed.toString()));
    }

    @Test
    void resolvesTheAuthoritativeVueProjectRoot() throws Exception {
        write("src/App.vue", "<template />");
        ArtifactPathResolver resolver = mock(ArtifactPathResolver.class);
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 73L)).thenReturn(tempDir);

        Map<String, Object> snapshot = new VueSourceSnapshotReader(resolver).read(73L);

        assertFalse(files(snapshot).isEmpty());
        verify(resolver).resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 73L);
    }

    private VueSourceSnapshotReader reader(Path root) {
        ArtifactPathResolver resolver = mock(ArtifactPathResolver.class);
        when(resolver.resolveActiveRoot(CodeGenTypeEnum.VUE_PROJECT, 42L)).thenReturn(root);
        return new VueSourceSnapshotReader(resolver);
    }

    @SuppressWarnings("unchecked")
    private List<Map<String, Object>> files(Map<String, Object> snapshot) {
        return (List<Map<String, Object>>) snapshot.get("files");
    }

    private void write(String relativePath, String content) throws IOException {
        writeAt(tempDir, relativePath, content);
    }

    private void writeAt(Path root, String relativePath, String content) throws IOException {
        Path file = root.resolve(relativePath);
        Files.createDirectories(file.getParent());
        Files.writeString(file, content, StandardCharsets.UTF_8);
    }

    private boolean createSymbolicLinkIfSupported(Path link, Path target) {
        try {
            Files.createSymbolicLink(link, target);
            assertTrue(Files.isSymbolicLink(link));
            return true;
        } catch (IOException | UnsupportedOperationException | SecurityException ignored) {
            return false;
        }
    }

    private boolean hasUnpairedSurrogate(String value) {
        for (int index = 0; index < value.length(); index++) {
            char current = value.charAt(index);
            if (Character.isHighSurrogate(current)) {
                if (index + 1 >= value.length() || !Character.isLowSurrogate(value.charAt(++index))) return true;
            } else if (Character.isLowSurrogate(current)) {
                return true;
            }
        }
        return false;
    }

    private String portable(Path path) {
        return path.toString().replace('\\', '/');
    }
}
