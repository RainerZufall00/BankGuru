// swift-tools-version: 5.10
import PackageDescription

// Everything that needs no screen: it also builds and is tested on Linux.
let package = Package(
    name: "BankGuruKit",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [.library(name: "BankGuruKit", targets: ["BankGuruKit"])],
    targets: [
        .target(name: "BankGuruKit"),
        .testTarget(name: "BankGuruKitTests", dependencies: ["BankGuruKit"], resources: [.copy("Fixtures")]),
    ]
)
