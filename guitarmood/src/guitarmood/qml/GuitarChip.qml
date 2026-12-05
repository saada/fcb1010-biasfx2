import QtQuick

// The guitar that's plugged in, next to TUNING: its name and its match, or "not calibrated".
// Click (or G) opens the guitar panel.
Rectangle {
    id: chip
    required property var guitars  // rig.guitars
    required property var c
    required property real u
    required property string fontFamily
    property bool showLabel: true
    signal clicked()

    readonly property var cur: guitars ? guitars.current : null
    readonly property bool listening: !!guitars && !!guitars.calibration && guitars.calibration.phase === "listening"
    readonly property color hue: listening ? c.red : cur && !cur.calibrated ? c.yellow : c.accent

    implicitWidth: row.implicitWidth + 22 * u
    implicitHeight: row.implicitHeight + 12 * u
    radius: 8 * u
    color: hit.containsMouse ? c.lighter_background : "transparent"
    border.width: Math.max(1, u)
    border.color: hue

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 8 * chip.u
        GuitarArt {  // the plugged-in guitar, on its side
            anchors.verticalCenter: parent.verticalCenter
            width: 74 * chip.u; height: 24 * chip.u
            horizontal: true
            look: chip.cur && chip.cur.look ? chip.cur.look : ({})
            image: chip.cur && chip.cur.image ? chip.cur.image : ""
        }
        Text {
            visible: chip.showLabel && !(chip.cur && chip.cur.image)
            anchors.verticalCenter: parent.verticalCenter
            text: "GUITAR"
            color: chip.c.dark_foreground
            font { family: chip.fontFamily; pixelSize: 13 * chip.u; bold: true; letterSpacing: 2 * chip.u }
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: chip.cur ? chip.cur.name.replace(/^(Sterling|Strandberg) /, "")
                             + (chip.cur.voices && chip.cur.voices.length > 1 ? " · " + (chip.cur.voices.find(v => v.id === chip.cur.voice) || {}).name : "") : "—"
            color: chip.c.bright_foreground
            font { family: chip.fontFamily; pixelSize: 16 * chip.u; bold: true }
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: chip.listening ? "● listening"
                  : !chip.cur ? ""
                  : chip.cur.reference ? "reference"
                  : chip.cur.calibrated ? chip.cur.summary : "not calibrated"
            color: chip.hue
            font { family: chip.fontFamily; pixelSize: 13 * chip.u; bold: chip.listening }
        }
    }
    MouseArea {
        id: hit
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: chip.clicked()
    }
}
