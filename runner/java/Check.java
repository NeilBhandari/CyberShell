import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Locale;
import javax.tools.Diagnostic;
import javax.tools.DiagnosticCollector;
import javax.tools.JavaCompiler;
import javax.tools.JavaFileObject;
import javax.tools.ToolProvider;

/** Compile an isolated set of application files. No build tools or annotation processors. */
public final class Check {
    private static final Path ROOT = Path.of("").toAbsolutePath().normalize();

    private static String relative(Path file) {
        return ROOT.relativize(file.toAbsolutePath().normalize()).toString().replace('\\', '/');
    }

    private static boolean application(Path path) {
        String name = relative(path);
        return name.endsWith(".java")
            && !name.matches("(?i)(.*/)?(tests?|__tests__|target|build|generated)/.*")
            && !name.matches(".*(Test|Tests|TestCase)\\.java$");
    }

    public static void main(String[] args) throws Exception {
        JavaCompiler compiler = ToolProvider.getSystemJavaCompiler();
        DiagnosticCollector<JavaFileObject> diagnostics = new DiagnosticCollector<>();
        List<Path> inputs;
        try (var files = Files.walk(ROOT)) {
            inputs = files.filter(Files::isRegularFile).filter(Check::application).sorted().toList();
        }
        if (inputs.isEmpty()) return;
        Path output = Path.of(args[0]).toAbsolutePath().normalize();
        var options = List.of("-proc:none", "-implicit:none", "--release", "21",
            "-encoding", "UTF-8", "-Xmaxerrs", "51", "-d", output.toString(),
            "--class-path", output.toString(), "--source-path", output.toString());
        try (var manager = compiler.getStandardFileManager(diagnostics, Locale.ROOT, StandardCharsets.UTF_8)) {
            var units = manager.getJavaFileObjectsFromPaths(inputs);
            boolean ok = compiler.getTask(Writer.nullWriter(), manager, diagnostics,
                options, null, units).call();
            // Never return the compiler log, symbols, paths outside the input, or source excerpts.
            System.out.println("javac\t" + Runtime.version().feature() + "\t" + (ok ? "passed" : "failed"));
            for (Path path : inputs) System.out.println("input\t" + relative(path));
            for (var d : diagnostics.getDiagnostics()) {
                if (d.getKind() != Diagnostic.Kind.ERROR) continue;
                if (d.getSource() == null || d.getLineNumber() < 1) {
                    System.out.println("incomplete");
                } else {
                    System.out.println("error\t" + relative(Path.of(d.getSource().toUri()))
                        + "\t" + d.getLineNumber() + "\t" + d.getCode());
                }
            }
        }
    }
}
