// Makes hub/tests/screens/clip.mov once: 2.0 s of 64x48 H.264 at 10 frames a second, a colour that moves, no sound.
// The hub's media checks read its poster, duration and size. Run: swift hub/tests/make_clip.swift hub/tests/screens/clip.mov
import AVFoundation
import CoreVideo

let out = URL(fileURLWithPath: CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "clip.mov")
try? FileManager.default.removeItem(at: out)
let (w, h, fps, frames) = (64, 48, Int32(10), 20)
let writer = try! AVAssetWriter(outputURL: out, fileType: .mov)
let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
    AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: w, AVVideoHeightKey: h,
    AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: 20_000]])
input.expectsMediaDataInRealTime = false
let pool = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA, kCVPixelBufferWidthKey as String: w, kCVPixelBufferHeightKey as String: h])
writer.add(input)
writer.startWriting()
writer.startSession(atSourceTime: .zero)
for i in 0..<frames {
    while !input.isReadyForMoreMediaData { usleep(1000) }
    var buffer: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, pool.pixelBufferPool!, &buffer)
    CVPixelBufferLockBaseAddress(buffer!, [])
    let base = CVPixelBufferGetBaseAddress(buffer!)!.assumingMemoryBound(to: UInt8.self)
    let row = CVPixelBufferGetBytesPerRow(buffer!)
    for y in 0..<h { for x in 0..<w {
        let p = base + y * row + x * 4
        p[0] = UInt8((x * 4 + i * 10) & 255); p[1] = UInt8(y * 5); p[2] = 200; p[3] = 255
    } }
    CVPixelBufferUnlockBaseAddress(buffer!, [])
    pool.append(buffer!, withPresentationTime: CMTime(value: CMTimeValue(i), timescale: fps))
}
input.markAsFinished()
writer.endSession(atSourceTime: CMTime(value: CMTimeValue(frames), timescale: fps))
let done = DispatchSemaphore(value: 0)
writer.finishWriting { done.signal() }
done.wait()
print(writer.status == .completed ? "wrote \(out.path)" : "failed: \(String(describing: writer.error))")
