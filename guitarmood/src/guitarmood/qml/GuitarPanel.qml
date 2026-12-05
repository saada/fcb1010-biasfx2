import QtQuick
import QtQuick.Layouts

// Guitars: the saved list (pick the one that's plugged in), and calibration: GuitarMood listens
// while you play and matches the guitar's level (and, from a same-phrase take of the JP70, its
// tone) to the JP70 every preset is voiced on (guitars.py, experiments D37).
Rectangle {
    id: panel
    required property var guitars  // rig.guitars
    required property var c
    required property real u
    required property string fontFamily
    readonly property var cal: guitars ? guitars.calibration : null
    readonly property string phase: cal ? cal.phase : "idle"
    readonly property var noise: guitars ? guitars.noise : null
    readonly property string noisePhase: noise ? noise.phase : "idle"
    readonly property var cur: guitars && guitars.current ? guitars.current : null
    readonly property bool typing: nameField.activeFocus
    signal close()

    color: Qt.rgba(c.darker_background.r, c.darker_background.g, c.darker_background.b, 0.92)
    MouseArea { anchors.fill: parent; onClicked: if (panel.phase !== "listening" && panel.noisePhase !== "listening") panel.close() }

    component Btn: Rectangle {
        id: btn
        property string text
        property color hue: panel.c.accent
        property bool primary: false
        property bool enabledBtn: true
        signal hit()
        implicitWidth: label.implicitWidth + 28 * panel.u
        implicitHeight: label.implicitHeight + 14 * panel.u
        radius: 8 * panel.u
        opacity: enabledBtn ? 1 : 0.4
        color: primary ? Qt.rgba(hue.r, hue.g, hue.b, area.containsMouse ? 0.35 : 0.22)
                       : area.containsMouse ? panel.c.lighter_background : "transparent"
        border.width: Math.max(1, panel.u)
        border.color: hue
        Text {
            id: label
            anchors.centerIn: parent
            text: btn.text
            color: btn.primary ? panel.c.bright_foreground : panel.c.foreground
            font { family: panel.fontFamily; pixelSize: 15 * panel.u; bold: btn.primary }
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            enabled: btn.enabledBtn
            cursorShape: Qt.PointingHandCursor
            onClicked: btn.hit()
        }
    }

    // The six bands as bars around 0 dB (±6), labelled.
    component EqBars: Row {
        id: bars
        property var eq: []
        property real h: 46 * panel.u
        spacing: 6 * panel.u
        Repeater {
            model: bars.eq.length
            Column {
                spacing: 2 * panel.u
                Item {
                    width: 30 * panel.u; height: bars.h
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 1; color: panel.c.selection }
                    Rectangle {
                        readonly property real v: Math.max(-6, Math.min(6, bars.eq[index]))
                        width: parent.width * 0.6; anchors.horizontalCenter: parent.horizontalCenter
                        height: Math.max(1, Math.abs(v) / 6 * bars.h / 2)
                        y: v >= 0 ? bars.h / 2 - height : bars.h / 2
                        radius: 2 * panel.u
                        color: v >= 0 ? panel.c.green : panel.c.orange
                    }
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: panel.guitars.bands[index] + "\n" + (bars.eq[index] >= 0 ? "+" : "") + bars.eq[index].toFixed(1)
                    horizontalAlignment: Text.AlignHCenter
                    color: panel.c.dark_foreground
                    font { family: panel.fontFamily; pixelSize: 11 * panel.u }
                }
            }
        }
    }

    Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width - 40 * panel.u, 1180 * panel.u)
        height: Math.min(parent.height - 40 * panel.u, 700 * panel.u)
        radius: 16 * panel.u
        color: panel.c.background
        border.width: Math.max(1, 2 * panel.u)
        border.color: panel.c.selection
        MouseArea { anchors.fill: parent }  // clicks inside don't close it

        RowLayout {
            anchors.fill: parent
            anchors.margins: 22 * panel.u
            spacing: 24 * panel.u

            // ---------------------------------------------------------- the saved guitars
            ColumnLayout {
                Layout.preferredWidth: parent.width * 0.5
                Layout.maximumWidth: parent.width * 0.5
                Layout.fillHeight: true
                spacing: 8 * panel.u
                Text {
                    text: "GUITARS"
                    color: panel.c.dark_foreground
                    font { family: panel.fontFamily; pixelSize: 15 * panel.u; bold: true; letterSpacing: 3 * panel.u }
                }
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: "Every preset is voiced on the JP70. Pick the guitar that's plugged in: its match runs in front of the whole rig."
                    color: panel.c.dark_foreground
                    font { family: panel.fontFamily; pixelSize: 13 * panel.u }
                }
                Flickable {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentHeight: list.implicitHeight
                    Column {
                        id: list
                        width: parent.width
                        spacing: 8 * panel.u
                        Repeater {
                            model: panel.guitars ? panel.guitars.items : []
                            Rectangle {
                                id: guitarRow
                                readonly property bool on: modelData.id === panel.guitars.active
                                readonly property string gid: modelData.id
                                readonly property string voiceOf: modelData.voice || ""
                                width: list.width
                                height: Math.max(col.implicitHeight + 18 * panel.u, 84 * panel.u)
                                radius: 10 * panel.u
                                color: on ? panel.c.selection : rowHit.containsMouse ? panel.c.lighter_background : "transparent"
                                border.width: on ? Math.max(1, 2 * panel.u) : Math.max(1, panel.u)
                                border.color: on ? panel.c.accent : panel.c.selection
                                MouseArea {
                                    id: rowHit
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    enabled: panel.phase !== "listening"
                                    onClicked: rig.selectGuitar(modelData.id)
                                }
                                GuitarArt {
                                    id: rowArt
                                    anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 8 * panel.u }
                                    width: 150 * panel.u; height: 56 * panel.u
                                    horizontal: true
                                    look: modelData.look || ({})
                                    image: modelData.image || ""
                                }
                                Column {
                                    id: col
                                    anchors { left: rowArt.right; right: parent.right; verticalCenter: parent.verticalCenter; margins: 12 * panel.u; leftMargin: 8 * panel.u }
                                    spacing: 2 * panel.u
                                    Text {
                                        width: parent.width
                                        text: modelData.name
                                        color: on ? panel.c.bright_foreground : panel.c.foreground
                                        font { family: panel.fontFamily; pixelSize: 17 * panel.u; bold: true }
                                        elide: Text.ElideRight
                                    }
                                    Row {  // the voice knob: one guitar, its sounds, each with its own match
                                        visible: modelData.voices && modelData.voices.length > 1
                                        spacing: 6 * panel.u
                                        Repeater {
                                            model: modelData.voices || []
                                            Rectangle {
                                                required property var modelData
                                                readonly property bool cur: modelData.id === guitarRow.voiceOf
                                                width: vt.implicitWidth + 16 * panel.u; height: vt.implicitHeight + 6 * panel.u
                                                radius: height / 2
                                                color: cur ? Qt.rgba(panel.c.accent.r, panel.c.accent.g, panel.c.accent.b, 0.25) : "transparent"
                                                border.width: Math.max(1, panel.u); border.color: cur ? panel.c.accent : panel.c.selection
                                                Text { id: vt; anchors.centerIn: parent; text: parent.modelData.name
                                                       color: parent.cur ? panel.c.bright_foreground : panel.c.foreground
                                                       font { family: panel.fontFamily; pixelSize: 12 * panel.u; bold: parent.cur } }
                                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                                            onClicked: rig.selectVoice(guitarRow.gid, parent.modelData.id) }
                                            }
                                        }
                                    }
                                    Text {
                                        width: parent.width
                                        visible: modelData.setting !== "" && !(modelData.voices && modelData.voices.length > 1)
                                        text: modelData.setting
                                        color: panel.c.dark_foreground
                                        font { family: panel.fontFamily; pixelSize: 13 * panel.u }
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        width: parent.width
                                        text: (on ? "● plugged in · " : "") + (modelData.error ? "⚠ " + modelData.error
                                              : modelData.reference ? "reference · flat"
                                              : modelData.calibrated ? modelData.summary + "  ·  " + (modelData.mode === "tone" ? "level + tone" : "level") + (modelData.at ? " · " + modelData.at : "")
                                              : "not calibrated: plays flat")
                                        color: modelData.error ? panel.c.orange : modelData.calibrated ? panel.c.accent : panel.c.yellow
                                        font { family: panel.fontFamily; pixelSize: 13 * panel.u }
                                        elide: Text.ElideRight
                                    }
                                }
                                Text {  // delete a saved guitar (a shipped one goes back to its shipped profile)
                                    visible: modelData.saved && !modelData.reference && panel.phase !== "listening"
                                    anchors { right: parent.right; top: parent.top; margins: 8 * panel.u }
                                    text: modelData.shipped ? "reset" : "delete"
                                    color: delHit.containsMouse ? panel.c.red : panel.c.dark_foreground
                                    font { family: panel.fontFamily; pixelSize: 12 * panel.u; underline: delHit.containsMouse }
                                    MouseArea {
                                        id: delHit
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: rig.deleteGuitar(modelData.id)
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Rectangle { Layout.fillHeight: true; width: Math.max(1, panel.u); color: panel.c.selection }

            // ---------------------------------------------------------- calibration
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 12 * panel.u

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: "CALIBRATE · " + (panel.guitars && panel.guitars.current ? panel.guitars.current.name : "")
                        color: panel.c.dark_foreground
                        elide: Text.ElideRight
                        font { family: panel.fontFamily; pixelSize: 15 * panel.u; bold: true; letterSpacing: 2 * panel.u }
                    }
                    Btn { text: "Close  (G)"; hue: panel.c.selection; enabledBtn: panel.phase !== "listening" && panel.noisePhase !== "listening"; onHit: panel.close() }
                }

                // idle: what to play, and the buttons
                ColumnLayout {
                    visible: panel.phase === "idle" || panel.phase === "error"
                    Layout.fillWidth: true
                    spacing: 12 * panel.u
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: panel.guitars ? panel.guitars.instructions : ""
                        color: panel.c.foreground
                        font { family: panel.fontFamily; pixelSize: 17 * panel.u }
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: "It listens to the dry input for 30 s of playing and measures how hard this guitar hits against the JP70. "
                              + (panel.guitars && panel.guitars.toneReference
                                 ? "A JP70 take of the same phrase is saved, so it can match the tone too."
                                 : "To match tone as well, calibrate the JP70 once with the same phrase and save it as the tone reference.")
                        color: panel.c.dark_foreground
                        font { family: panel.fontFamily; pixelSize: 14 * panel.u }
                    }
                    Text {
                        visible: panel.phase === "error"
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: "⚠ " + (panel.cal ? panel.cal.detail || "" : "")
                        color: panel.c.orange
                        font { family: panel.fontFamily; pixelSize: 15 * panel.u }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 10 * panel.u
                        Btn {
                            text: "● Calibrate " + (panel.guitars && panel.guitars.current ? panel.guitars.current.name.replace(/^(Sterling|Strandberg) /, "") : "")
                            primary: true; hue: panel.c.red
                            onHit: rig.startCalibration(panel.guitars.active)
                        }
                    }
                }

                // noise gate: the Guitar Gate before the amps, set from this guitar's own idle noise (D45)
                ColumnLayout {
                    visible: panel.phase === "idle" || panel.phase === "error"
                    Layout.fillWidth: true
                    Layout.topMargin: 10 * panel.u
                    spacing: 10 * panel.u
                    Rectangle { Layout.fillWidth: true; height: Math.max(1, panel.u); color: panel.c.selection }
                    Text {
                        Layout.fillWidth: true
                        text: "NOISE GATE · " + (panel.cur ? (panel.cur.gate > -95 ? panel.cur.gate.toFixed(1) + " dB" : "off")
                                                           + (panel.cur.gateMeasured ? "  ·  measured, noise " + Number(panel.cur.gateFloor).toFixed(1) + " dBFS"
                                                                                     : "  ·  default, not measured") : "")
                        color: panel.cur && panel.cur.gateMeasured ? panel.c.accent : panel.c.dark_foreground
                        elide: Text.ElideRight
                        font { family: panel.fontFamily; pixelSize: 15 * panel.u; bold: true; letterSpacing: 1 * panel.u }
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: panel.noisePhase === "listening" ? (panel.guitars ? panel.guitars.noiseInstructions : "")
                              : "Mute the strings and it listens for 3 s to this guitar's own hum and hiss, then sets the gate before the amps "
                                + "just over it, so the noise never opens it and your notes do."
                        color: panel.noisePhase === "listening" ? panel.c.foreground : panel.c.dark_foreground
                        font { family: panel.fontFamily; pixelSize: (panel.noisePhase === "listening" ? 17 : 14) * panel.u }
                    }
                    Rectangle {  // 3 s progress, with the level coming in
                        visible: panel.noisePhase === "listening"
                        Layout.fillWidth: true
                        height: 10 * panel.u
                        radius: height / 2
                        color: panel.c.lighter_background
                        Rectangle {
                            width: parent.width * Math.min(1, panel.noise ? panel.noise.elapsed / panel.noise.target : 0)
                            height: parent.height
                            radius: parent.radius
                            color: panel.noise && panel.noise.level_db > -45 ? panel.c.orange : panel.c.accent
                        }
                    }
                    Text {
                        visible: panel.noisePhase !== "idle"
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: !panel.noise ? ""
                              : panel.noisePhase === "listening" ? panel.noise.elapsed.toFixed(1) + " / " + panel.noise.target.toFixed(0) + " s  ·  "
                                                                   + panel.noise.level_db.toFixed(1) + " dBFS" + (panel.noise.level_db > -45 ? "  ·  something is ringing" : "")
                              : panel.noisePhase === "saved" ? "✓ Gate at " + panel.noise.result.threshold_db.toFixed(1) + " dB: the noise reads "
                                                               + panel.noise.result.floor_db.toFixed(1) + " dBFS. Saved for this guitar" + (panel.cur && panel.cur.voice ? "'s " + panel.cur.voice.replace("voice", "Voice ") : "") + "."
                              : "⚠ " + (panel.noise.detail || "")
                        color: panel.noisePhase === "error" ? panel.c.orange : panel.noisePhase === "saved" ? panel.c.green : panel.c.foreground
                        font { family: panel.fontFamily; pixelSize: 15 * panel.u }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 10 * panel.u
                        Btn {
                            visible: panel.noisePhase !== "listening"
                            text: "◐ Measure noise"
                            primary: true
                            onHit: rig.measureNoise(panel.guitars.active)
                        }
                        Btn { visible: panel.noisePhase === "listening"; text: "Cancel"; hue: panel.c.selection; onHit: rig.cancelNoise() }
                    }
                }

                // listening: progress, level meter, the note under the fingers
                ColumnLayout {
                    visible: panel.phase === "listening" || panel.phase === "analysing"
                    Layout.fillWidth: true
                    spacing: 14 * panel.u
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: panel.phase === "analysing" ? "Measuring…" : panel.guitars ? panel.guitars.instructions : ""
                        color: panel.c.foreground
                        font { family: panel.fontFamily; pixelSize: 17 * panel.u }
                    }
                    Text {
                        text: "PLAYED  " + (panel.cal ? Math.floor(panel.cal.played || 0) : 0) + " / " + (panel.cal ? panel.cal.target : 30) + " s"
                        color: panel.c.dark_foreground
                        font { family: panel.fontFamily; pixelSize: 13 * panel.u; bold: true; letterSpacing: 2 * panel.u }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        height: 14 * panel.u
                        radius: height / 2
                        color: panel.c.selection
                        Rectangle {
                            height: parent.height; radius: parent.radius
                            width: parent.width * Math.min(1, panel.cal ? (panel.cal.played || 0) / panel.cal.target : 0)
                            color: panel.c.accent
                        }
                    }
                    Text {
                        text: "INPUT"
                        color: panel.c.dark_foreground
                        font { family: panel.fontFamily; pixelSize: 13 * panel.u; bold: true; letterSpacing: 2 * panel.u }
                    }
                    Item {  // -60..0 dBFS: the bar is the level, the tick the held peak
                        Layout.fillWidth: true
                        height: 22 * panel.u
                        readonly property real lvl: panel.cal ? Math.max(0, Math.min(1, ((panel.cal.level_db || -120) + 60) / 60)) : 0
                        readonly property real pk: panel.cal ? Math.max(0, Math.min(1, ((panel.cal.peak_db || -120) + 60) / 60)) : 0
                        readonly property bool clip: !!panel.cal && panel.cal.peak_db > -1
                        Rectangle { anchors.fill: parent; radius: 4 * panel.u; color: panel.c.selection }
                        Rectangle { height: parent.height; radius: 4 * panel.u; width: parent.width * parent.lvl; color: parent.clip ? panel.c.red : panel.c.green }
                        Rectangle { x: parent.width * parent.pk - width / 2; width: 3 * panel.u; height: parent.height; color: parent.clip ? panel.c.red : panel.c.yellow }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: panel.cal && panel.cal.peak_db > -1 ? "⚠ CLIPPING: turn the interface's input gain down"
                                  : panel.cal ? "peak " + (panel.cal.peak_db || -120).toFixed(1) + " dBFS" : ""
                            color: panel.cal && panel.cal.peak_db > -1 ? panel.c.red : panel.c.dark_foreground
                            font { family: panel.fontFamily; pixelSize: 14 * panel.u; bold: !!panel.cal && panel.cal.peak_db > -1 }
                        }
                        Text {
                            text: panel.cal && panel.cal.note ? panel.cal.note : ""
                            color: panel.c.accent
                            font { family: panel.fontFamily; pixelSize: 40 * panel.u; bold: true }
                        }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 10 * panel.u
                        visible: panel.phase === "listening"
                        Btn { text: "Done: measure now"; primary: true; enabledBtn: !!panel.cal && panel.cal.played >= 8; onHit: rig.finishCalibration() }
                        Btn { text: "Cancel"; hue: panel.c.selection; onHit: rig.cancelCalibration() }
                    }
                }

                // done: the result and what to keep
                ColumnLayout {
                    visible: panel.phase === "done"
                    Layout.fillWidth: true
                    spacing: 12 * panel.u
                    readonly property var r: panel.cal && panel.cal.result ? panel.cal.result : null
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: !parent.r ? "" : parent.r.level_db === null ? "No notes to measure the level from."
                              : "Hits " + Math.abs(parent.r.level_db).toFixed(1) + " dB " + (parent.r.level_db >= 0 ? "harder" : "softer")
                                + " than the JP70 (" + parent.r.level_notes + " notes compared)"
                        color: panel.c.bright_foreground
                        font { family: panel.fontFamily; pixelSize: 22 * panel.u; bold: true }
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: panel.cal ? "Level match: " + panel.cal.summaryLevel + (panel.cal.summaryTone ? "     Level + tone: " + panel.cal.summaryTone : "")
                                          + "     quality: " + (parent.r ? parent.r.quality : "") : ""
                        color: panel.c.foreground
                        font { family: panel.fontFamily; pixelSize: 15 * panel.u }
                    }
                    EqBars { visible: !!panel.cal && !!panel.cal.toneEq && panel.cal.toneEq.length > 0; eq: panel.cal && panel.cal.toneEq ? panel.cal.toneEq : [] }
                    Repeater {
                        model: parent.r ? parent.r.warnings : []
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: "⚠ " + modelData
                            color: panel.c.orange
                            font { family: panel.fontFamily; pixelSize: 14 * panel.u }
                        }
                    }
                    Text {
                        visible: !!panel.cal && !!panel.cal.isReference
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: panel.cal && panel.cal.toneSaved ? "✓ Saved as the tone reference: calibrate the other guitars with the same phrase."
                              : "This is the reference guitar: its level match corrects today's input gain against the takes the presets were levelled on."
                        color: panel.c.dark_foreground
                        font { family: panel.fontFamily; pixelSize: 14 * panel.u }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 10 * panel.u
                        Btn { text: "Use level match"; primary: true; onHit: rig.applyCalibration("level", "") }
                        Btn { visible: !!panel.cal && !!panel.cal.summaryTone; text: "Use level + tone"; primary: true; hue: panel.c.green; onHit: rig.applyCalibration("tone", "") }
                        Btn { visible: !!panel.cal && !!panel.cal.isReference && !panel.cal.toneSaved; text: "Save as tone reference"; hue: panel.c.cyan; onHit: rig.saveToneReference() }
                        Btn { text: "Discard"; hue: panel.c.selection; onHit: rig.cancelCalibration() }
                    }
                    RowLayout {  // or keep it as a new guitar (another switch position, another voice)
                        Layout.fillWidth: true
                        spacing: 10 * panel.u
                        Rectangle {
                            Layout.fillWidth: true
                            height: nameField.implicitHeight + 16 * panel.u
                            radius: 8 * panel.u
                            color: "transparent"
                            border.width: Math.max(1, panel.u)
                            border.color: nameField.activeFocus ? panel.c.accent : panel.c.selection
                            TextInput {
                                id: nameField
                                anchors { fill: parent; margins: 8 * panel.u }
                                verticalAlignment: TextInput.AlignVCenter
                                color: panel.c.bright_foreground
                                font { family: panel.fontFamily; pixelSize: 15 * panel.u }
                                clip: true
                                Text {
                                    visible: !nameField.text && !nameField.activeFocus
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: "…or save as a new guitar: name it (e.g. Boden neck, Voice 1)"
                                    color: panel.c.dark_foreground
                                    font: nameField.font
                                }
                            }
                        }
                        Btn {
                            text: "Save new"
                            enabledBtn: nameField.text.trim().length > 0
                            onHit: { rig.applyCalibration(panel.cal && panel.cal.summaryTone ? "tone" : "level", nameField.text); nameField.text = "" }
                        }
                    }
                }
                Item { Layout.fillHeight: true }
            }
        }
    }
}
