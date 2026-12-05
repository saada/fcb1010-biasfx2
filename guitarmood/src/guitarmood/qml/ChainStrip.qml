import QtQuick

// The signal path of what's playing, left to right: the guitar match, the DAW stages this bank
// switches, then the preset's blocks. Lit = in the sound now; hollow = bypassed; "?" = the rig
// can't know until the next press (a joined session).
Flow {
    id: strip
    required property var chain   // rig.state.chain
    required property var c
    required property real u
    required property string fontFamily
    spacing: 6 * u

    function hueOf(b) {
        return ({ guitar: c.yellow, wah: c.magenta, vibe: c.bright_magenta, octaver: c.green, chorus: c.bright_cyan,
                  harmony: c.bright_magenta, boost: c.orange, drive: c.red, amp: c.accent, cab: c.accent,
                  echo: c.cyan, ambience: c.blue, stereo: c.accent })[b.role] || c.accent
    }

    Repeater {
        model: strip.chain || []
        Row {
            spacing: 6 * strip.u
            Text {  // the wire between blocks
                visible: index > 0
                anchors.verticalCenter: parent.verticalCenter
                text: "›"
                color: strip.c.muted
                font { family: strip.fontFamily; pixelSize: 20 * strip.u; bold: true }
            }
            Rectangle {
                id: pill
                readonly property bool on: modelData.on === true
                readonly property bool unknown: modelData.on === null || modelData.on === undefined
                readonly property color hue: strip.hueOf(modelData)
                width: col.implicitWidth + 22 * strip.u
                height: col.implicitHeight + 12 * strip.u
                radius: 9 * strip.u
                color: on ? Qt.rgba(hue.r, hue.g, hue.b, 0.17) : "transparent"
                border.width: Math.max(1, (on ? 2 : 1) * strip.u)
                border.color: on ? hue : strip.c.selection
                opacity: on || unknown ? 1 : 0.55
                Behavior on color { ColorAnimation { duration: 160 } }
                Column {
                    id: col
                    anchors.centerIn: parent
                    spacing: 1 * strip.u
                    Row {
                        spacing: 6 * strip.u
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 7 * strip.u; height: width; radius: width / 2
                            color: pill.on ? pill.hue : "transparent"
                            border.width: Math.max(1, strip.u)
                            border.color: pill.on ? pill.hue : strip.c.muted
                        }
                        Text {
                            text: modelData.name.toUpperCase() + (pill.unknown ? " ?" : "")
                            color: pill.on ? pill.hue : strip.c.dark_foreground
                            font { family: strip.fontFamily; pixelSize: 11 * strip.u; bold: true; letterSpacing: 1.5 * strip.u }
                        }
                    }
                    Text {
                        visible: text.length > 0
                        text: modelData.label + (modelData.detail ? " · " + modelData.detail : "")
                        color: pill.on ? strip.c.bright_foreground : strip.c.dark_foreground
                        font { family: strip.fontFamily; pixelSize: 13 * strip.u; bold: pill.on }
                    }
                }
            }
        }
    }
}
