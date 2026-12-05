// min.qml driven from QML itself, for Qt's C++ `qml` runner: the stand-in for a cxx-qt /
// Qt Bridge for Rust app, whose UI cost is Qt's (C++) and whose logic would set `value`.
// IDLE_S / STREAM_S come in as the window's properties via -- args (see ui_bench.py).
import QtQuick

Min {
    id: m
    property int tick: 0
    property real idleS: Number(Qt.application.arguments[Qt.application.arguments.length - 2])
    property real streamS: Number(Qt.application.arguments[Qt.application.arguments.length - 1])
    property bool first: false
    onFrameSwapped: if (!first) { first = true; console.log("FIRST_FRAME") }
    Timer { interval: m.idleS * 1000; running: true; onTriggered: pump.running = true }
    Timer { interval: (m.idleS + m.streamS) * 1000; running: true; onTriggered: Qt.exit(0) }
    Timer { id: pump; interval: 10; repeat: true
        onTriggered: { m.tick++; var ph = (m.tick % 200) / 200; m.value = Math.round(127 * Math.abs(1 - 2 * ph)) } }
}
