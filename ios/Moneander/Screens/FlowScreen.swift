import MoneanderKit
import SwiftUI

/// The flow of money across the whole screen. An iPhone turns for it, however it is held.
struct FlowScreen: View {
    let o: Overview
    /// With a category to open, or without
    let close: (Side?) -> Void
    @Environment(Store.self) private var store

    var body: some View {
        VStack(spacing: 6) {
            HStack(spacing: 4) {
                MonthArrow(o: o, by: -1, size: 44)
                MonthMenu(o: o, short: false)
                MonthArrow(o: o, by: 1, size: 44)
                Spacer(minLength: 8)
                Text("\(o.headline): \(o.headlineAmount)").font(.subheadline).lineLimit(2).multilineTextAlignment(.trailing)
                Button { leave() } label: { Image(systemName: "xmark").frame(minWidth: 44, minHeight: 44).contentShape(.rect) }
                    .accessibilityLabel(tr("Schließen"))
            }
            Group {
                if o.expense.isEmpty {
                    Text(tr("In diesem Monat gibt es noch keine Ausgaben.")).frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    Diagram(o: o) { leave(to: Side(month: o.month, space: store.space, side: $0, slice: $1)) }
                        .padding(.bottom, 8)
                }
            }
            .swipes(through: o, overButtons: true)
        }
        .buttonStyle(.plain)
        .dynamicTypeSize(...DynamicTypeSize.xLarge)  // The lists below the diagram grow with the text, this cannot.
        .foregroundStyle(.white)
        .tint(.white)
        .padding(.horizontal)
        .padding(.top, 4)
        .background(Color.hero, ignoresSafeAreaEdges: .all)
        .statusBarHidden()
        .accessibilityElement(children: .contain)
        .accessibilityAddTraits(.isModal)  // not the arrows of the page behind it
        .accessibilityIdentifier("flow")
        .task { Sideways.turn(true) }  // only then the page is there, and can say how it wants to be held
        .onDisappear { Sideways.turn(false) }
    }

    private func leave(to side: Side? = nil) {
        Sideways.turn(false)
        close(side)
    }
}

private struct Diagram: View {
    let o: Overview
    let open: (String, Slice) -> Void
    @ScaledMetric private var line = 30.0

    var body: some View {
        GeometryReader { room in
            let flow = MoneyFlow(o, height: room.size.height, line: line)
            let left = min(max(room.size.width * 0.19, 100), 180), right = min(max(room.size.width * 0.35, 150), 330)
            let start = left + 10, end = room.size.width - right - 10, trunk = start + (end - start) * 0.32
            ZStack(alignment: .topLeading) {
                ForEach(flow.from) { b in
                    ribbon(b, Ribbon(x: start, y: b.edge, toX: trunk, toY: b.trunk, thickness: b.thickness))
                    name(b) {
                        VStack(alignment: .trailing, spacing: 0) {
                            Text(b.entry.name).font(.footnote).foregroundStyle(.white.opacity(0.85))
                            Text(Format.euro(b.entry.amount, whole: true)).fontWeight(.medium).monospacedDigit()
                        }
                        .frame(width: left, height: b.height, alignment: .trailing)
                    }
                    .offset(y: b.top)
                }
                ForEach(flow.to) { b in
                    ribbon(b, Ribbon(x: trunk, y: b.trunk, toX: end, toY: b.edge, thickness: b.thickness))
                    name(b) {
                        HStack {
                            Text(b.entry.name)
                            Spacer(minLength: 8)
                            Text(Format.euro(b.entry.amount, whole: true)).fontWeight(.medium).monospacedDigit().layoutPriority(1)
                        }
                        .frame(width: right, height: b.height)
                    }
                    .offset(x: end + 10, y: b.top)
                }
                Rectangle().fill(.white).frame(width: 8, height: flow.thickness).offset(x: trunk - 4, y: flow.top)
            }
        }
    }

    /// The names are buttons already, so nobody needs to hear the bands as well.
    private func ribbon(_ b: MoneyFlow.Band, _ shape: Ribbon) -> some View {
        shape.fill(color(b.entry.kind)).contentShape(shape).onTapGesture { if let slice = b.entry.slice { open(side(b), slice) } }
            .accessibilityHidden(true)
    }

    @ViewBuilder private func name(_ b: MoneyFlow.Band, @ViewBuilder _ text: () -> some View) -> some View {
        let line = text().lineLimit(1).minimumScaleFactor(0.8).contentShape(.rect)
        if let slice = b.entry.slice {
            Button { open(side(b), slice) } label: { line }
        } else {
            line.accessibilityElement(children: .combine)
        }
    }

    private func side(_ b: MoneyFlow.Band) -> String { b.entry.kind.rawValue }

    /// As on the card of the overview
    private func color(_ kind: MoneyFlow.Kind) -> Color {
        switch kind {
        case .expense: .mint
        case .income, .used, .saving: .teal
        case .due: .white.opacity(0.5)
        case .left: .white
        }
    }
}

private struct Ribbon: Shape {
    let x, y, toX, toY, thickness: Double

    func path(in _: CGRect) -> Path {
        let half = (x + toX) / 2
        return Path { p in
            p.move(to: CGPoint(x: x, y: y))
            p.addCurve(to: CGPoint(x: toX, y: toY), control1: CGPoint(x: half, y: y), control2: CGPoint(x: half, y: toY))
            p.addLine(to: CGPoint(x: toX, y: toY + thickness))
            p.addCurve(to: CGPoint(x: x, y: y + thickness), control1: CGPoint(x: half, y: toY + thickness), control2: CGPoint(x: half, y: y + thickness))
        }
    }
}

/// Turns the screen of an iPhone for the flow of money, even if the phone is held upright or locked that way.
final class Sideways: NSObject, UIApplicationDelegate {
    private static var before: UIInterfaceOrientation?

    func application(_: UIApplication, supportedInterfaceOrientationsFor _: UIWindow?) -> UIInterfaceOrientationMask {
        Self.before != nil ? .landscape : UIDevice.current.userInterfaceIdiom == .pad ? .all : .allButUpsideDown
    }

    static func turn(_ on: Bool) {
        guard UIDevice.current.userInterfaceIdiom == .phone, on != (before != nil),
            let scene = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }).first
        else { return }
        // Afterwards the way it was, except for a phone that is held sideways anyway.
        let wanted: UIInterfaceOrientationMask = on ? .landscape : before?.isLandscape == true ? .allButUpsideDown : .portrait
        before = on ? scene.effectiveGeometry.interfaceOrientation : nil
        var top = scene.keyWindow?.rootViewController
        while let next = top?.presentedViewController { top = next }
        top?.setNeedsUpdateOfSupportedInterfaceOrientations()
        scene.requestGeometryUpdate(.iOS(interfaceOrientations: wanted))
    }
}
