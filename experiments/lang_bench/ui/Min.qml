// The minimal GuitarMood-like window (experiments D43), shared by PySide6 (min_pyside.py) and the
// C++ qml runner (min_runner.qml): a title, an EXP meter bar and its value, 800x480.
import QtQuick
import QtQuick.Window

Window {
    id: win
    width: 800; height: 480; visible: true
    color: "#1e1e2e"
    property int value: 0
    Text { x: 32; y: 32; text: "GuitarMood · minimal"; color: "#cdd6f4"; font.pixelSize: 32 }
    Text { x: 32; y: 96; text: "EXP A  " + win.value; color: "#a6adc8"; font.pixelSize: 24 }
    Rectangle {
        x: 32; y: 150; width: 736; height: 40; color: "#313244"; radius: 6
        Rectangle { width: parent.width * win.value / 127; height: 40; color: "#a6e3a1"; radius: 6 }
    }
}
