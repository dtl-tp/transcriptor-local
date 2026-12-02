import Foundation
import Darwin

// ============================================================================
// Transcriptor Local — Launcher nativo Mach-O para Transcriptor.app (macOS arm64)
// ============================================================================
// Motivo arquitectónico:
//   Ejecuta `<Resources>/runtime/bin/python3 <Resources>/app/main.py` usando `execv`
//   para reemplazar el proceso del bundle y que macOS TCC vincule los permisos de
//   Micrófono y Grabación de Audio del Sistema directamente a `Transcriptor.app`.
// ============================================================================

private func resolveResourcesPath() -> String {
    if let resPath = Bundle.main.resourcePath, !resPath.isEmpty {
        return resPath
    }
    let exeURL = URL(fileURLWithPath: CommandLine.arguments[0]).resolvingSymlinksInPath()
    return exeURL.deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Resources").path
}

let resourcesPath = resolveResourcesPath()
let appDir = (resourcesPath as NSString).appendingPathComponent("app")
let runtimePython = ((resourcesPath as NSString).appendingPathComponent("runtime/bin/python3"))
let tapBinary = ((resourcesPath as NSString).appendingPathComponent("bin/transcriptor-audio-tap"))
let mainPy = (appDir as NSString).appendingPathComponent("main.py")

let dataDir = (NSHomeDirectory() as NSString).appendingPathComponent("Library/Application Support/Transcriptor/data")
do {
    try FileManager.default.createDirectory(atPath: dataDir, withIntermediateDirectories: true, attributes: nil)
} catch {
    fputs("[Transcriptor Launcher] Aviso creando carpeta de datos \(dataDir): \(error.localizedDescription)\n", stderr)
}

setenv("TRANSCRIPTOR_DATA_DIR", dataDir, 1)
setenv("TRANSCRIPTOR_AUDIO_TAP_BIN", tapBinary, 1)
setenv("PYTHONUTF8", "1", 1)
setenv("PYTHONDONTWRITEBYTECODE", "1", 1)
setenv("PYTHONPATH", appDir, 1)

_ = FileManager.default.changeCurrentDirectoryPath(appDir)

guard FileManager.default.isExecutableFile(atPath: runtimePython) else {
    fputs("[Transcriptor Launcher] Error: no se encontró Python embebido ejecutable en \(runtimePython)\n", stderr)
    exit(1)
}

guard FileManager.default.fileExists(atPath: mainPy) else {
    fputs("[Transcriptor Launcher] Error: no se encontró main.py en \(mainPy)\n", stderr)
    exit(1)
}

let cPython = strdup(runtimePython)
let cMainPy = strdup(mainPy)
var cArgs: [UnsafeMutablePointer<CChar>?] = [cPython, cMainPy, nil]

execv(runtimePython, &cArgs)

// Solo se alcanza si execv falla
perror("[Transcriptor Launcher] Falló execv")
exit(1)
