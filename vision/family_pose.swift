import Foundation
import Vision
import ImageIO

// Normalized, top-left coordinates only. No face templates or identity matching.
func extract(_ url: URL) throws -> [String:Any] {
    let pose = VNDetectHumanBodyPoseRequest()
    let face = VNDetectFaceRectanglesRequest()
    let human = VNDetectHumanRectanglesRequest()
    human.upperBodyOnly = false
    let handler = VNImageRequestHandler(url: url, options: [:])
    try handler.perform([pose,face,human])
    func box(_ obs: VNDetectedObjectObservation) -> [Double] {
        let b=obs.boundingBox
        return [b.minX,1-b.maxY,b.width,b.height,Double(obs.confidence)]
    }
    let poses = try (pose.results ?? []).map { obs in
        try [VNHumanBodyPoseObservation.JointName.nose,.neck,.root,.leftAnkle,.rightAnkle,.leftWrist,.rightWrist,.leftShoulder,.rightShoulder].map { name -> [Double] in
            let p = try obs.recognizedPoint(name)
            return [p.location.x,1-p.location.y,Double(p.confidence)]
        }
    }
    return ["poses":poses,"faces":(face.results ?? []).map(box),"people":(human.results ?? []).map(box)]
}
for name in CommandLine.arguments.dropFirst() {
    autoreleasepool {
        do {
            let url=URL(fileURLWithPath:name)
            guard url.isFileURL, url.pathExtension=="jpg", (try url.resourceValues(forKeys: [.isSymbolicLinkKey])).isSymbolicLink != true else {throw CocoaError(.fileReadUnknown)}
            let data = try JSONSerialization.data(withJSONObject:extract(url))
            print(String(decoding:data,as:UTF8.self))
        } catch {print("null")}
    }
}
