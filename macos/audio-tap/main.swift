import Foundation
import CoreAudio
import AVFoundation
import AudioToolbox
import Darwin

// ============================================================================
// Transcriptor Local — macOS Core Audio Process Tap Helper (Apple Silicon)
// ============================================================================
// Compilación (sin dependencias externas / SPM):
//   swiftc -O -target arm64-apple-macos14.2 \
//     -framework CoreAudio -framework AVFoundation -framework AudioToolbox -framework Foundation \
//     macos/audio-tap/main.swift -o transcriptor-audio-tap
//
// Contrato inmutable de I/O:
//   - stdout: PCM raw signed 16-bit little-endian (Int16), 1 canal (mono), 16000 Hz (o --sample-rate)
//   - stderr: Eventos JSON en una línea por evento (started, restarted, tcc_silence_suspected, error, stopped)
//   - Señales: SIGTERM / SIGINT detienen y liberan todos los objetos Core Audio limpiamente.
// ============================================================================

struct CLIOptions {
    var sampleRate: Double = 16000.0
    var excludedPIDs: [pid_t] = []
    var watchdogSeconds: Double = 2.5
    var tccSilenceSeconds: Double = 3.0
}

func parseCLIOptions() -> CLIOptions {
    var opts = CLIOptions()
    let args = CommandLine.arguments
    var i = 1
    while i < args.count {
        let arg = args[i]
        switch arg {
        case "--sample-rate":
            if i + 1 < args.count, let val = Double(args[i + 1]), val >= 8000, val <= 96000 {
                opts.sampleRate = val
                i += 1
            }
        case "--exclude-pid":
            if i + 1 < args.count, let val = Int32(args[i + 1]), val > 0 {
                opts.excludedPIDs.append(pid_t(val))
                i += 1
            }
        case "--watchdog-sec":
            if i + 1 < args.count, let val = Double(args[i + 1]), val >= 1.0, val <= 30.0 {
                opts.watchdogSeconds = val
                i += 1
            }
        case "--tcc-silence-sec":
            if i + 1 < args.count, let val = Double(args[i + 1]), val >= 1.0, val <= 30.0 {
                opts.tccSilenceSeconds = val
                i += 1
            }
        default:
            break
        }
        i += 1
    }
    return opts
}

func emitEvent(_ event: String, fields: [String: Any] = [:]) {
    var payload: [String: Any] = [
        "event": event,
        "ts": Date().timeIntervalSince1970
    ]
    for (k, v) in fields {
        payload[k] = v
    }
    guard let data = try? JSONSerialization.data(withJSONObject: payload, options: []),
          var line = String(data: data, encoding: .utf8) else {
        return
    }
    line.append("\n")
    line.withCString { cstr in
        let len = strlen(cstr)
        _ = Darwin.write(STDERR_FILENO, cstr, len)
    }
}

func writeAllToStdout(_ bytes: UnsafeRawPointer, count: Int) -> Bool {
    var totalWritten = 0
    while totalWritten < count {
        let written = Darwin.write(STDOUT_FILENO, bytes.advanced(by: totalWritten), count - totalWritten)
        if written > 0 {
            totalWritten += written
        } else if written == -1 {
            if errno == EINTR {
                continue
            }
            return false
        } else {
            return false
        }
    }
    return true
}

@available(macOS 14.2, *)
final class SystemAudioTapController {
    private let options: CLIOptions
    private let controlQueue = DispatchQueue(label: "transcriptor.audiotap.control")
    private let ioQueue = DispatchQueue(label: "transcriptor.audiotap.io", qos: .userInteractive)
    private let stateLock = NSLock()

    private var tapID: AudioObjectID = AudioObjectID(kAudioObjectUnknown)
    private var aggregateDeviceID: AudioObjectID = AudioObjectID(kAudioObjectUnknown)
    private var ioProcID: AudioDeviceIOProcID?
    private var monitoredOutputDeviceID: AudioObjectID = AudioObjectID(kAudioObjectUnknown)

    private var inputFormat: AVAudioFormat?
    private var outputFormat: AVAudioFormat?
    private var converter: AVAudioConverter?

    private var defaultOutputListenerBlock: AudioObjectPropertyListenerBlock?
    private var sampleRateListenerBlock: AudioObjectPropertyListenerBlock?
    private var watchdogTimer: DispatchSourceTimer?

    private var isStopping: Bool = false
    private var isRestarting: Bool = false
    private var lastCallbackUptimeNs: UInt64 = DispatchTime.now().uptimeNanoseconds
    private var startUptimeNs: UInt64 = DispatchTime.now().uptimeNanoseconds
    private var sawNonZeroAudio: Bool = false
    private var tccSilenceReported: Bool = false

    init(options: CLIOptions) {
        self.options = options
    }

    func start() {
        controlQueue.async { [weak self] in
            guard let self = self else { return }
            self.installDefaultOutputListener()
            do {
                try self.setupTapPipeline()
                self.startWatchdog()
                emitEvent("started", fields: [
                    "sample_rate": Int(self.options.sampleRate),
                    "channels": 1,
                    "format": "pcm_s16le"
                ])
            } catch {
                emitEvent("error", fields: [
                    "stage": "startup",
                    "message": error.localizedDescription
                ])
                self.teardownTapPipeline()
                exit(1)
            }
        }
    }

    func stopAndExit(code: Int32 = 0) {
        controlQueue.async { [weak self] in
            guard let self = self else { exit(code) }
            if self.isStopping {
                return
            }
            self.isStopping = true
            self.watchdogTimer?.cancel()
            self.watchdogTimer = nil
            self.removeDefaultOutputListener()
            self.teardownTapPipeline()
            emitEvent("stopped")
            exit(code)
        }
    }

    private func scheduleRestart(reason: String) {
        controlQueue.async { [weak self] in
            guard let self = self, !self.isStopping, !self.isRestarting else { return }
            self.isRestarting = true
            emitEvent("restarting", fields: ["reason": reason])
            self.teardownTapPipeline()

            // Breve pausa de estabilización (300ms) para permitir que macOS asiente Bluetooth HFP/A2DP
            self.controlQueue.asyncAfter(deadline: .now() + 0.3) { [weak self] in
                guard let self = self else { return }
                defer { self.isRestarting = false }
                if self.isStopping { return }
                do {
                    try self.setupTapPipeline()
                    emitEvent("restarted", fields: ["reason": reason])
                } catch {
                    self.teardownTapPipeline()
                    emitEvent("error", fields: [
                        "stage": "restart",
                        "reason": reason,
                        "message": error.localizedDescription
                    ])
                }
            }
        }
    }

    // MARK: - Core Audio Pipeline Setup & Teardown

    private func setupTapPipeline() throws {
        // 1. Excluir este proceso y los PIDs indicados para evitar bucles de retroalimentación
        var targetPIDs = Set(options.excludedPIDs)
        targetPIDs.insert(getpid())
        let excludedObjects = resolveProcessObjectIDs(for: targetPIDs)

        // 2. Crear CATapDescription global mono (captura todo el audio del sistema salvo excluidos)
        let tapDesc = CATapDescription(monoGlobalTapButExcludeProcesses: excludedObjects)
        tapDesc.uuid = UUID()
        tapDesc.isPrivate = true
        tapDesc.muteBehavior = .unmuted

        var newTapID = AudioObjectID(kAudioObjectUnknown)
        let tapStatus = AudioHardwareCreateProcessTap(tapDesc, &newTapID)
        guard tapStatus == noErr, newTapID != AudioObjectID(kAudioObjectUnknown) else {
            throw makeCoreAudioError("AudioHardwareCreateProcessTap", status: tapStatus)
        }
        self.tapID = newTapID

        // 3. Consultar el formato nativo (ASBD) del tap creado
        var sourceASBD = try getTapStreamFormat(tapID: newTapID)
        guard let inFmt = AVAudioFormat(streamDescription: &sourceASBD) else {
            throw NSError(domain: "AudioTap", code: -10, userInfo: [
                NSLocalizedDescriptionKey: "No se pudo construir AVAudioFormat desde ASBD del tap"
            ])
        }
        guard let outFmt = AVAudioFormat(
            commonFormat: .pcmFormatInt16,
            sampleRate: options.sampleRate,
            channels: 1,
            interleaved: true
        ) else {
            throw NSError(domain: "AudioTap", code: -11, userInfo: [
                NSLocalizedDescriptionKey: "No se pudo construir AVAudioFormat de salida Int16"
            ])
        }
        guard let conv = AVAudioConverter(from: inFmt, to: outFmt) else {
            throw NSError(domain: "AudioTap", code: -12, userInfo: [
                NSLocalizedDescriptionKey: "No se pudo inicializar AVAudioConverter (\(inFmt.sampleRate)Hz -> \(outFmt.sampleRate)Hz)"
            ])
        }
        conv.sampleRateConverterQuality = AVAudioQuality.high.rawValue

        self.inputFormat = inFmt
        self.outputFormat = outFmt
        self.converter = conv

        // 4. Crear Private Aggregate Device anclado al dispositivo de salida actual si existe
        let defaultOutID = getDefaultOutputDeviceID()
        let defaultOutUID = (defaultOutID != AudioObjectID(kAudioObjectUnknown)) ? getDeviceUID(deviceID: defaultOutID) : nil

        var aggregateDesc: [String: Any] = [
            kAudioAggregateDeviceNameKey: "TranscriptorSystemTap",
            kAudioAggregateDeviceUIDKey: "local.transcriptor.aggregate.\(UUID().uuidString)",
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceIsStackedKey: false,
            kAudioAggregateDeviceTapAutoStartKey: true,
            kAudioAggregateDeviceTapListKey: [
                [
                    kAudioSubTapUIDKey: tapDesc.uuid.uuidString,
                    kAudioSubTapDriftCompensationKey: true
                ]
            ]
        ]
        if let uid = defaultOutUID {
            aggregateDesc[kAudioAggregateDeviceMainSubDeviceKey] = uid
            aggregateDesc[kAudioAggregateDeviceSubDeviceListKey] = [
                [kAudioSubDeviceUIDKey: uid]
            ]
        }

        var newAggID = AudioObjectID(kAudioObjectUnknown)
        var aggStatus = AudioHardwareCreateAggregateDevice(aggregateDesc as CFDictionary, &newAggID)
        if (aggStatus != noErr || newAggID == AudioObjectID(kAudioObjectUnknown)) && defaultOutUID != nil {
            // Fallback tap-only si el dispositivo de salida está en transición (ej. Bluetooth HFP)
            aggregateDesc.removeValue(forKey: kAudioAggregateDeviceMainSubDeviceKey)
            aggregateDesc.removeValue(forKey: kAudioAggregateDeviceSubDeviceListKey)
            newAggID = AudioObjectID(kAudioObjectUnknown)
            aggStatus = AudioHardwareCreateAggregateDevice(aggregateDesc as CFDictionary, &newAggID)
        }
        guard aggStatus == noErr, newAggID != AudioObjectID(kAudioObjectUnknown) else {
            throw makeCoreAudioError("AudioHardwareCreateAggregateDevice", status: aggStatus)
        }
        self.aggregateDeviceID = newAggID

        if defaultOutID != AudioObjectID(kAudioObjectUnknown) {
            installSampleRateListener(deviceID: defaultOutID)
        }

        // 5. Registrar IOProc Block en ioQueue y arrancar captura (aquí macOS evalúa/dispara TCC)
        var newProcID: AudioDeviceIOProcID?
        let procStatus = AudioDeviceCreateIOProcIDWithBlock(&newProcID, newAggID, ioQueue) {
            [weak self] _, inInputData, _, _, _ in
            self?.handleIOBuffer(inputData: inInputData)
        }
        guard procStatus == noErr, let validProcID = newProcID else {
            throw makeCoreAudioError("AudioDeviceCreateIOProcIDWithBlock", status: procStatus)
        }
        self.ioProcID = validProcID

        let nowNs = DispatchTime.now().uptimeNanoseconds
        stateLock.lock()
        lastCallbackUptimeNs = nowNs
        startUptimeNs = nowNs
        stateLock.unlock()

        let startStatus = AudioDeviceStart(newAggID, validProcID)
        guard startStatus == noErr else {
            throw makeCoreAudioError("AudioDeviceStart", status: startStatus)
        }
    }

    private func teardownTapPipeline() {
        removeSampleRateListener()

        if let procID = ioProcID, aggregateDeviceID != AudioObjectID(kAudioObjectUnknown) {
            AudioDeviceStop(aggregateDeviceID, procID)
            AudioDeviceDestroyIOProcID(aggregateDeviceID, procID)
            ioProcID = nil
        }

        if aggregateDeviceID != AudioObjectID(kAudioObjectUnknown) {
            AudioHardwareDestroyAggregateDevice(aggregateDeviceID)
            aggregateDeviceID = AudioObjectID(kAudioObjectUnknown)
        }

        if tapID != AudioObjectID(kAudioObjectUnknown) {
            AudioHardwareDestroyProcessTap(tapID)
            tapID = AudioObjectID(kAudioObjectUnknown)
        }

        // Sincronizar con ioQueue antes de liberar el conversor/formatos para evitar data races
        ioQueue.sync {
            self.converter = nil
            self.inputFormat = nil
            self.outputFormat = nil
        }
    }

    // MARK: - Audio Conversion & Streaming

    private func handleIOBuffer(inputData: UnsafePointer<AudioBufferList>) {
        let nowNs = DispatchTime.now().uptimeNanoseconds
        stateLock.lock()
        lastCallbackUptimeNs = nowNs
        let alreadySawSignal = sawNonZeroAudio
        stateLock.unlock()

        guard let inFmt = inputFormat,
              let outFmt = outputFormat,
              let conv = converter else {
            return
        }

        let srcBuffers = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: inputData))
        guard let firstBuf = srcBuffers.first, firstBuf.mData != nil, firstBuf.mDataByteSize > 0 else {
            return
        }

        let bytesPerFrame = inFmt.streamDescription.pointee.mBytesPerFrame
        guard bytesPerFrame > 0 else { return }
        let frameCount = AVAudioFrameCount(firstBuf.mDataByteSize / bytesPerFrame)
        guard frameCount > 0 else { return }

        guard let inBuffer = AVAudioPCMBuffer(pcmFormat: inFmt, frameCapacity: frameCount) else {
            return
        }
        inBuffer.frameLength = frameCount

        let dstBuffers = UnsafeMutableAudioBufferListPointer(inBuffer.mutableAudioBufferList)
        let copyCount = min(srcBuffers.count, dstBuffers.count)
        for idx in 0..<copyCount {
            if let sPtr = srcBuffers[idx].mData, let dPtr = dstBuffers[idx].mData {
                let nBytes = min(Int(srcBuffers[idx].mDataByteSize), Int(dstBuffers[idx].mDataByteSize))
                if nBytes > 0 {
                    memcpy(dPtr, sPtr, nBytes)
                }
            }
        }

        let ratio = outFmt.sampleRate / inFmt.sampleRate
        let outCapacity = AVAudioFrameCount(ceil(Double(frameCount) * ratio)) + 64
        guard let outBuffer = AVAudioPCMBuffer(pcmFormat: outFmt, frameCapacity: outCapacity) else {
            return
        }

        var convError: NSError? = nil
        var provided = false
        let status = conv.convert(to: outBuffer, error: &convError) { _, outStatus in
            if !provided {
                provided = true
                outStatus.pointee = .haveData
                return inBuffer
            } else {
                outStatus.pointee = .noDataNow
                return nil
            }
        }

        if status == .error || convError != nil {
            return
        }

        let outFrames = Int(outBuffer.frameLength)
        guard outFrames > 0, let int16Ptr = outBuffer.int16ChannelData?[0] else {
            return
        }

        // Comprobar si hay señal no-cero para el diagnóstico de silencio TCC
        if !alreadySawSignal {
            var nonZero = false
            for i in 0..<outFrames {
                if int16Ptr[i] != 0 {
                    nonZero = true
                    break
                }
            }
            if nonZero {
                stateLock.lock()
                sawNonZeroAudio = true
                stateLock.unlock()
            }
        }

        let byteCount = outFrames * MemoryLayout<Int16>.size
        if !writeAllToStdout(int16Ptr, count: byteCount) {
            // El proceso padre cerró el pipe de stdout: salir limpiamente
            stopAndExit(code: 0)
        }
    }

    // MARK: - Watchdog (Bluetooth A2DP <-> HFP) & TCC Silence Check

    private func startWatchdog() {
        let timer = DispatchSource.makeTimerSource(queue: controlQueue)
        timer.schedule(deadline: .now() + 0.5, repeating: 0.5)
        timer.setEventHandler { [weak self] in
            guard let self = self, !self.isStopping, !self.isRestarting else { return }
            let nowNs = DispatchTime.now().uptimeNanoseconds

            self.stateLock.lock()
            let lastNs = self.lastCallbackUptimeNs
            let startedNs = self.startUptimeNs
            let hasSignal = self.sawNonZeroAudio
            let reportedTCC = self.tccSilenceReported
            self.stateLock.unlock()

            let elapsedSinceCallback = Double(nowNs &- lastNs) / 1_000_000_000.0
            if elapsedSinceCallback > self.options.watchdogSeconds {
                self.scheduleRestart(reason: "buffer_watchdog")
                return
            }

            let elapsedSinceStart = Double(nowNs &- startedNs) / 1_000_000_000.0
            if !hasSignal && !reportedTCC && elapsedSinceStart >= self.options.tccSilenceSeconds {
                self.stateLock.lock()
                self.tccSilenceReported = true
                self.stateLock.unlock()
                emitEvent("tcc_silence_suspected", fields: [
                    "message": "Solo se recibió silencio absoluto durante \(Int(self.options.tccSilenceSeconds))s. Verifica el permiso de Audio del Sistema (NSAudioCaptureUsageDescription) en Ajustes del Sistema > Privacidad y Seguridad > Grabación de pantalla y audio del sistema."
                ])
            }
        }
        timer.resume()
        self.watchdogTimer = timer
    }

    // MARK: - Core Audio Property Listeners & Helpers

    private func installDefaultOutputListener() {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDefaultOutputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        let block: AudioObjectPropertyListenerBlock = { [weak self] _, _ in
            self?.scheduleRestart(reason: "default_output_changed")
        }
        defaultOutputListenerBlock = block
        _ = AudioObjectAddPropertyListenerBlock(
            AudioObjectID(kAudioObjectSystemObject),
            &addr,
            controlQueue,
            block
        )
    }

    private func removeDefaultOutputListener() {
        guard let block = defaultOutputListenerBlock else { return }
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDefaultOutputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        _ = AudioObjectRemovePropertyListenerBlock(
            AudioObjectID(kAudioObjectSystemObject),
            &addr,
            controlQueue,
            block
        )
        defaultOutputListenerBlock = nil
    }

    private func installSampleRateListener(deviceID: AudioObjectID) {
        removeSampleRateListener()
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyNominalSampleRate,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        let block: AudioObjectPropertyListenerBlock = { [weak self] _, _ in
            self?.scheduleRestart(reason: "sample_rate_changed")
        }
        monitoredOutputDeviceID = deviceID
        sampleRateListenerBlock = block
        _ = AudioObjectAddPropertyListenerBlock(deviceID, &addr, controlQueue, block)
    }

    private func removeSampleRateListener() {
        guard let block = sampleRateListenerBlock,
              monitoredOutputDeviceID != AudioObjectID(kAudioObjectUnknown) else {
            return
        }
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyNominalSampleRate,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        _ = AudioObjectRemovePropertyListenerBlock(monitoredOutputDeviceID, &addr, controlQueue, block)
        sampleRateListenerBlock = nil
        monitoredOutputDeviceID = AudioObjectID(kAudioObjectUnknown)
    }

    private func getDefaultOutputDeviceID() -> AudioObjectID {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDefaultOutputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var deviceID = AudioObjectID(kAudioObjectUnknown)
        var size = UInt32(MemoryLayout<AudioObjectID>.size)
        let status = AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject),
            &addr,
            0,
            nil,
            &size,
            &deviceID
        )
        return (status == noErr) ? deviceID : AudioObjectID(kAudioObjectUnknown)
    }

    private func getDeviceUID(deviceID: AudioObjectID) -> String? {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyDeviceUID,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var unmanagedUID: Unmanaged<CFString>?
        var size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        let status = AudioObjectGetPropertyData(deviceID, &addr, 0, nil, &size, &unmanagedUID)
        guard status == noErr, let cfStr = unmanagedUID?.takeRetainedValue() else {
            return nil
        }
        return cfStr as String
    }

    private func getTapStreamFormat(tapID: AudioObjectID) throws -> AudioStreamBasicDescription {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioTapPropertyFormat,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var asbd = AudioStreamBasicDescription()
        var size = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        let status = AudioObjectGetPropertyData(tapID, &addr, 0, nil, &size, &asbd)
        guard status == noErr else {
            throw makeCoreAudioError("AudioObjectGetPropertyData(kAudioTapPropertyFormat)", status: status)
        }
        return asbd
    }

    private func resolveProcessObjectIDs(for pids: Set<pid_t>) -> [AudioObjectID] {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyProcessObjectList,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var size: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size) == noErr,
              size > 0 else {
            return []
        }

        let count = Int(size) / MemoryLayout<AudioObjectID>.size
        var objects = [AudioObjectID](repeating: 0, count: count)
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &objects) == noErr else {
            return []
        }

        var matched: [AudioObjectID] = []
        for objID in objects {
            var pidAddr = AudioObjectPropertyAddress(
                mSelector: kAudioProcessPropertyPID,
                mScope: kAudioObjectPropertyScopeGlobal,
                mElement: kAudioObjectPropertyElementMain
            )
            var pid: pid_t = 0
            var pidSize = UInt32(MemoryLayout<pid_t>.size)
            if AudioObjectGetPropertyData(objID, &pidAddr, 0, nil, &pidSize, &pid) == noErr,
               pids.contains(pid) {
                matched.append(objID)
            }
        }
        return matched
    }

    private func makeCoreAudioError(_ fn: String, status: OSStatus) -> NSError {
        return NSError(domain: "CoreAudio", code: Int(status), userInfo: [
            NSLocalizedDescriptionKey: "\(fn) falló con OSStatus \(status)"
        ])
    }
}

// MARK: - Main Entrypoint

// Ignorar SIGPIPE para manejar cierre del pipe de stdout de forma controlada sin crash
signal(SIGPIPE, SIG_IGN)

guard #available(macOS 14.2, *) else {
    emitEvent("error", fields: [
        "stage": "preflight",
        "message": "Se requiere macOS 14.2 o superior para Core Audio Process Taps."
    ])
    exit(2)
}

let cliOptions = parseCLIOptions()
let controller = SystemAudioTapController(options: cliOptions)

// Manejar SIGTERM y SIGINT limpiamente mediante DispatchSource
signal(SIGTERM, SIG_IGN)
signal(SIGINT, SIG_IGN)

let sigTermSource = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
sigTermSource.setEventHandler {
    controller.stopAndExit(code: 0)
}
sigTermSource.resume()

let sigIntSource = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
sigIntSource.setEventHandler {
    controller.stopAndExit(code: 0)
}
sigIntSource.resume()

controller.start()
dispatchMain()
