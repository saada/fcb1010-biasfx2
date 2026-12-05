import QtQuick
import QtQuick.Layouts

// SW10: the board becomes a tuner. The note, a needle over ±50 cents, a strobe that stands still
// when the string is in tune, and every string of the plugged-in guitar with the one you're
// playing lit (tuner.py reads the dry input to a tenth of a cent). The rig is muted meanwhile.
Rectangle {
    id: view
    required property var t       // rig.tunerState
    required property var c
    required property real u
    required property string fontFamily
    property bool compact: false

    readonly property bool pitched: !!t && !!t.pitched
    readonly property real cents: pitched ? t.cents : 0
    readonly property real absC: Math.abs(cents)
    readonly property color hue: !pitched ? c.muted
                                : absC <= 2 ? c.green
                                : absC <= 10 ? c.yellow
                                : c.red
    color: c.background

    // the tuner reading feeds a smoothed needle position
    property real needle: pitched ? Math.max(-50, Math.min(50, cents)) : 0
    Behavior on needle { SmoothedAnimation { velocity: 220; easing.type: Easing.OutQuad } }

    // the strobe: stripes drift right when sharp, left when flat, and stand still in tune
    property real phase: 0
    FrameAnimation {
        running: view.visible && view.pitched
        onTriggered: view.phase = (view.phase + view.cents * 0.9 * frameTime) % 1
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: (view.compact ? 14 : 28) * view.u
        spacing: (view.compact ? 8 : 16) * view.u

        // ---------------------------------------------------------------- header
        RowLayout {
            Layout.fillWidth: true
            spacing: 14 * view.u
            Rectangle {
                width: 12 * view.u; height: width; radius: width / 2
                color: view.c.red
                SequentialAnimation on opacity {
                    loops: Animation.Infinite; running: view.visible
                    NumberAnimation { to: 0.25; duration: 900; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 1; duration: 900; easing.type: Easing.InOutSine }
                }
            }
            Text {
                text: "TUNER"
                color: view.c.bright_foreground
                font { family: view.fontFamily; pixelSize: 22 * view.u; bold: true; letterSpacing: 4 * view.u }
            }
            Text {
                Layout.fillWidth: true
                text: "rig muted" + (view.t && view.t.guitar ? " · " + view.t.guitar : "") + " · SW10 or T to play"
                color: view.c.dark_foreground
                elide: Text.ElideRight
                font { family: view.fontFamily; pixelSize: 15 * view.u }
            }
            Rectangle {  // back to playing (the same as SW10)
                width: doneText.implicitWidth + 24 * view.u; height: 34 * view.u
                radius: 8 * view.u
                color: doneHit.containsMouse ? Qt.rgba(view.c.green.r, view.c.green.g, view.c.green.b, 0.3) : "transparent"
                border.width: Math.max(1, view.u)
                border.color: view.c.green
                Text {
                    id: doneText
                    anchors.centerIn: parent
                    text: "▶ PLAY"
                    color: view.c.green
                    font { family: view.fontFamily; pixelSize: 15 * view.u; bold: true; letterSpacing: 2 * view.u }
                }
                MouseArea { id: doneHit; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: rig.toggleTuner() }
            }
            // A4 reference: − 440 Hz +
            Row {
                spacing: 6 * view.u
                Repeater {
                    model: [{ d: -1, s: "−" }, { d: 0, s: "" }, { d: 1, s: "+" }]
                    Rectangle {
                        readonly property bool mid: modelData.d === 0
                        width: mid ? a4Text.implicitWidth + 20 * view.u : 34 * view.u
                        height: 34 * view.u
                        radius: 8 * view.u
                        color: !mid && a4Hit.containsMouse ? view.c.lighter_background : "transparent"
                        border.width: Math.max(1, view.u)
                        border.color: mid ? "transparent" : view.c.selection
                        Text {
                            id: a4Text
                            anchors.centerIn: parent
                            text: parent.mid ? "A4 = " + (view.t && view.t.a4 ? view.t.a4.toFixed(0) : "440") + " Hz" : modelData.s
                            color: parent.mid ? view.c.foreground : view.c.bright_foreground
                            font { family: view.fontFamily; pixelSize: (parent.mid ? 15 : 20) * view.u; bold: !parent.mid }
                        }
                        MouseArea {
                            id: a4Hit
                            anchors.fill: parent
                            enabled: !parent.mid
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: rig.setA4((view.t && view.t.a4 ? view.t.a4 : 440) + modelData.d)
                        }
                    }
                }
            }
        }

        // ---------------------------------------------------------------- the note
        Item {
            id: noteBox
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 80 * view.u
            readonly property real big: Math.min(height * 0.68, 230 * view.u)

            Rectangle {  // in tune and held: a soft ring behind the note
                anchors.centerIn: noteRow
                width: noteBox.big * 1.18; height: width; radius: width / 2
                color: Qt.rgba(view.c.green.r, view.c.green.g, view.c.green.b, 0.08)
                border.width: 4 * view.u
                border.color: view.c.green
                opacity: view.pitched && view.t.held ? 0.7 : 0
                scale: view.pitched && view.t.held ? 1 : 0.8
                Behavior on opacity { NumberAnimation { duration: 220 } }
                Behavior on scale { NumberAnimation { duration: 340; easing.type: Easing.OutBack } }
            }
            Row {
                id: noteRow
                anchors { horizontalCenter: parent.horizontalCenter; verticalCenter: parent.verticalCenter; verticalCenterOffset: -readouts.height / 2 }
                spacing: 6 * view.u
                Text {
                    id: letter
                    text: view.pitched ? view.t.note.charAt(0) : "–"
                    color: view.pitched ? (view.t.live ? view.hue : Qt.darker(view.hue, 1.6)) : view.c.muted
                    font { family: view.fontFamily; pixelSize: noteBox.big; bold: true }
                    Behavior on color { ColorAnimation { duration: 140 } }
                }
                Column {
                    anchors.verticalCenter: letter.verticalCenter
                    Text {
                        text: view.pitched && view.t.note.length > 1 ? "♯" : " "
                        color: letter.color
                        font { family: view.fontFamily; pixelSize: noteBox.big * 0.36; bold: true }
                    }
                    Text {
                        text: view.pitched ? view.t.octave : ""
                        color: view.c.dark_foreground
                        font { family: view.fontFamily; pixelSize: noteBox.big * 0.24; bold: true }
                    }
                }
            }
            Row {
                id: readouts
                anchors { horizontalCenter: parent.horizontalCenter; top: noteRow.bottom; topMargin: 4 * view.u }
                spacing: 22 * view.u
                Text {
                    anchors.baseline: hzText.baseline
                    text: view.pitched ? (view.cents >= 0 ? "+" : "−") + Math.abs(view.cents).toFixed(1) + " ¢" : "play a string"
                    color: view.pitched ? view.hue : view.c.dark_foreground
                    font { family: view.fontFamily; pixelSize: 38 * view.u; bold: view.pitched }
                }
                Text {
                    id: hzText
                    visible: view.pitched
                    text: view.pitched ? view.t.hz.toFixed(2) + " Hz" : ""
                    color: view.c.dark_foreground
                    font { family: view.fontFamily; pixelSize: 20 * view.u }
                }
                Text {
                    anchors.baseline: hzText.baseline
                    visible: view.pitched && view.t.string >= 0
                    text: view.pitched && view.t.string >= 0 ? "string " + (view.t.strings.length - view.t.string) : ""
                    color: view.c.dark_foreground
                    font { family: view.fontFamily; pixelSize: 20 * view.u }
                }
                Text {
                    anchors.baseline: hzText.baseline
                    visible: view.pitched && view.t.held
                    text: "✓ IN TUNE"
                    color: view.c.green
                    font { family: view.fontFamily; pixelSize: 20 * view.u; bold: true; letterSpacing: 2 * view.u }
                }
            }
        }

        // ---------------------------------------------------------------- needle scale
        Item {
            id: meter
            Layout.fillWidth: true
            Layout.preferredHeight: 70 * view.u
            readonly property real mid: width / 2
            readonly property real px: (width - 40 * view.u) / 100  // per cent
            Rectangle {  // the green zone, ±2 cents
                x: meter.mid - 2 * meter.px; width: 4 * meter.px; height: parent.height * 0.62
                radius: 3 * view.u
                color: Qt.rgba(view.c.green.r, view.c.green.g, view.c.green.b, view.pitched && view.absC <= 2 ? 0.45 : 0.18)
            }
            Repeater {
                model: 21  // a tick every 5 cents
                Item {
                    readonly property int cv: -50 + index * 5
                    x: meter.mid + cv * meter.px
                    Rectangle {
                        x: -width / 2
                        width: Math.max(1, (cv % 10 === 0 ? 2 : 1) * view.u)
                        height: (cv === 0 ? 44 : cv % 10 === 0 ? 28 : 16) * view.u
                        y: (44 * view.u - height) / 2
                        color: cv === 0 ? view.c.bright_foreground : view.c.muted
                    }
                    Text {
                        visible: cv % 10 === 0
                        anchors.horizontalCenter: parent.left
                        y: 48 * view.u
                        text: cv === 0 ? "0" : (cv > 0 ? "+" + cv : "−" + (-cv))
                        color: view.c.dark_foreground
                        font { family: view.fontFamily; pixelSize: 12 * view.u }
                    }
                }
            }
            Rectangle {  // the needle
                x: meter.mid + view.needle * meter.px - width / 2
                y: -6 * view.u
                width: 6 * view.u; height: 56 * view.u; radius: width / 2
                color: view.hue
                opacity: view.pitched ? (view.t.live ? 1 : 0.45) : 0.25
                Rectangle {
                    anchors.centerIn: parent
                    width: parent.width * 3.2; height: parent.height * 1.1; radius: width / 2
                    color: Qt.rgba(view.hue.r, view.hue.g, view.hue.b, 0.18)
                    z: -1
                }
            }
            Text {
                anchors { left: parent.left; top: parent.top }
                text: "♭ flat"
                color: view.c.dark_foreground
                font { family: view.fontFamily; pixelSize: 13 * view.u }
            }
            Text {
                anchors { right: parent.right; top: parent.top }
                text: "sharp ♯"
                color: view.c.dark_foreground
                font { family: view.fontFamily; pixelSize: 13 * view.u }
            }
        }

        // ---------------------------------------------------------------- strobe
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: (view.compact ? 22 : 34) * view.u
            radius: 8 * view.u
            color: view.c.darker_background
            clip: true
            border.width: Math.max(1, view.u)
            border.color: view.pitched && view.absC <= 2 ? view.c.green : view.c.selection
            readonly property real stripe: 36 * view.u
            Repeater {
                model: Math.ceil(parent.width / parent.stripe) + 2
                Rectangle {
                    x: (index - 1 + view.phase) * parent.stripe
                    width: parent.stripe / 2; height: parent.height
                    color: view.hue
                    opacity: view.pitched ? (view.absC <= 2 ? 0.75 : 0.45) : 0.08
                }
            }
        }

        // ---------------------------------------------------------------- the strings
        RowLayout {
            Layout.fillWidth: true
            spacing: 10 * view.u
            Repeater {
                model: view.t && view.t.strings ? view.t.strings : []
                Rectangle {
                    readonly property bool near: !!modelData.near
                    readonly property color sh: near ? view.hue : modelData.tuned ? view.c.green : view.c.selection
                    Layout.fillWidth: true
                    Layout.preferredHeight: (view.compact ? 56 : 86) * view.u
                    radius: 12 * view.u
                    color: near ? Qt.rgba(view.hue.r, view.hue.g, view.hue.b, 0.16) : view.c.lighter_background
                    border.width: near ? Math.max(2, 3 * view.u) : Math.max(1, view.u)
                    border.color: sh
                    scale: near ? 1.04 : 1
                    Behavior on scale { NumberAnimation { duration: 140 } }
                    Text {
                        anchors { left: parent.left; top: parent.top; margins: 8 * view.u }
                        text: (view.t.strings.length - index)
                        color: view.c.dark_foreground
                        font { family: view.fontFamily; pixelSize: 12 * view.u; bold: true }
                    }
                    Text {
                        anchors { right: parent.right; top: parent.top; margins: 8 * view.u }
                        visible: !!modelData.tuned
                        text: "✓"
                        color: view.c.green
                        font { family: view.fontFamily; pixelSize: 15 * view.u; bold: true }
                    }
                    Column {
                        anchors.centerIn: parent
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: modelData.name
                            color: near ? view.c.bright_foreground : view.c.foreground
                            font { family: view.fontFamily; pixelSize: (view.compact ? 22 : 34) * view.u; bold: true }
                        }
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: near && modelData.cents !== null ? (modelData.cents >= 0 ? "+" : "−") + Math.abs(modelData.cents).toFixed(1) + "¢"
                                  : modelData.hz.toFixed(1) + " Hz"
                            color: near ? view.hue : view.c.dark_foreground
                            font { family: view.fontFamily; pixelSize: 13 * view.u; bold: near }
                        }
                    }
                }
            }
        }

        // signal: how hard the string is reaching the tuner
        RowLayout {
            Layout.fillWidth: true
            spacing: 10 * view.u
            Text {
                text: "INPUT"
                color: view.c.dark_foreground
                font { family: view.fontFamily; pixelSize: 12 * view.u; bold: true; letterSpacing: 2 * view.u }
            }
            Rectangle {
                Layout.fillWidth: true
                height: 6 * view.u
                radius: height / 2
                color: view.c.selection
                Rectangle {
                    height: parent.height; radius: parent.radius
                    width: parent.width * Math.max(0, Math.min(1, ((view.t && view.t.level_db !== undefined ? view.t.level_db : -90) + 70) / 70))
                    color: view.c.accent
                    Behavior on width { NumberAnimation { duration: 60 } }
                }
            }
            Text {
                text: view.t && view.t.error ? "⚠ " + view.t.error : ""
                color: view.c.orange
                font { family: view.fontFamily; pixelSize: 13 * view.u }
            }
        }
    }
}
