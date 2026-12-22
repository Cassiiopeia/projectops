// Prints the text lines of one image, read on this Mac (Vision). Usage: swift read_screen_text.swift <png>
import Foundation
import Vision

let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["ko-KR", "en-US"]
try VNImageRequestHandler(url: URL(fileURLWithPath: CommandLine.arguments[1])).perform([request])
for observation in request.results ?? [] {
    if let best = observation.topCandidates(1).first { print(best.string) }
}
