// swift-tools-version: 5.10
import PackageDescription

// Everything that needs no screen: it also builds and is tested on Linux.
let package = Package(
    name: "MoneanderKit",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [.library(name: "MoneanderKit", targets: ["MoneanderKit"])],
    targets: [
        .target(name: "MoneanderKit"),
        .testTarget(name: "MoneanderKitTests", dependencies: ["MoneanderKit"], resources: [.copy("Fixtures")]),
    ]
)
