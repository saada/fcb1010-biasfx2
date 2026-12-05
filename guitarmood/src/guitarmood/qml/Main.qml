import QtQuick
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: win
    width: 1400
    height: 820
    minimumWidth: 320
    minimumHeight: 220
    visible: true
    title: "GuitarMood"

    readonly property var c: rig.colors
    readonly property var st: rig.state
    readonly property var status: rig.status
    readonly property var sw: st.switches
    readonly property bool compact: width < 700 || height < 430
    readonly property bool wide: !compact && width > height * 1.45
    // Everything is sized in u, so the board fills whatever tile Hyprland gives it.
    readonly property real u: compact ? Math.max(0.55, Math.min(width / 560, height / 380))
                                      : Math.max(0.45, Math.min(width / (wide ? 1760 : 1320), height / 820))
    readonly property var active: sw.find(s => s.on && (s.kind === "scene" || s.kind === "song"))
    readonly property string engine: status.engine || "starting"
    readonly property var pitch: status.pitch
    readonly property bool shifted: !!pitch && pitch.st !== 0
    property bool guitarsOpen: false
    property bool searchOpen: false
    property bool vibeOpen: false
    readonly property bool typing: guitarPanel.typing || searchPanel.typing || vibePanel.typing
    function openSearch() { searchOpen = true; searchPanel.open() }
    function retune(step) {  // [ and ]: one choice down / up
        if (!pitch) return
        const sts = pitch.choices.map(c => c.st)
        const i = sts.indexOf(pitch.st) + step
        if (i >= 0 && i < sts.length) rig.setTuning(sts[i])
    }
    function pitchLine() {
        if (!pitch) return ""
        if (pitch.phase === "error") return "⚠ tuning: " + pitch.detail
        if (pitch.phase === "applying" || pitch.phase === "saved") return pitch.detail
        return ""
    }

    color: c.background
    // Palette values arrive as strings; typed colors expose .r/.g/.b for tints.
    readonly property color yellow: c.yellow
    readonly property color engineColor: engineHue()
    readonly property color dim: c.darker_background

    function hueFor(s) {
        if (!s) return c.accent
        if (s.kind === "scene")
            return ({ rhythm: c.red, solo: c.yellow, clean: c.bright_cyan, acoustic: c.green, crunch: c.orange })[s.key] || c.accent
        if (s.kind === "song") return c.accent
        return ({ tuner: c.yellow, harmony: c.bright_magenta, wah: c.magenta })[s.key] || c.green
    }
    function engineHue() {
        return ({ live: c.green, demo: c.cyan, starting: c.yellow, stopping: c.yellow, error: c.red })[engine] || c.muted
    }
    function engineText() {
        return ({ live: "RIG LIVE", demo: "DISPLAY ONLY", starting: "STARTING", stopping: "STOPPING", error: "ERROR" })[engine] || engine.toUpperCase()
    }

    // Closing the window (SUPER+W, the launcher toggle, logout) turns the rig off cleanly.
    onClosing: function (close) {
        close.accepted = false
        rig.shutdown()
    }

    // Keys mirror the board: 1-9 and 0 are SW1-SW10, Up/Down step a bank (loading its SW1).
    Repeater {
        model: 10
        Item {
            Shortcut {
                sequence: String((index + 1) % 10)
                enabled: !win.typing
                onActivated: rig.pressSwitch(index + 1)
            }
        }
    }
    Shortcut { sequences: ["Up", "PgUp"]; onActivated: if (win.st.up) rig.loadBank(win.st.up.number) }
    Shortcut { sequences: ["Down", "PgDown"]; onActivated: if (win.st.down) rig.loadBank(win.st.down.number) }
    Shortcut { sequence: "["; enabled: !win.typing; onActivated: win.retune(-1) }
    Shortcut { sequence: "]"; enabled: !win.typing; onActivated: win.retune(1) }
    Shortcut {
        sequence: "G"; enabled: !win.typing
        onActivated: if (!win.guitarsOpen || !rig.guitars.calibration || rig.guitars.calibration.phase !== "listening") win.guitarsOpen = !win.guitarsOpen
    }
    Shortcut { sequence: "T"; enabled: !win.typing; onActivated: rig.toggleTuner() }
    Shortcut { sequences: ["/", "Ctrl+K", "Ctrl+F"]; enabled: !win.typing && !win.searchOpen; onActivated: win.openSearch() }
    Shortcut { sequence: "V"; enabled: !win.typing; onActivated: win.vibeOpen = !win.vibeOpen }
    Shortcut { sequence: "Escape"; enabled: win.vibeOpen && !win.typing; onActivated: win.vibeOpen = false }
    Shortcut { sequence: "Escape"; enabled: win.guitarsOpen; onActivated: if (!rig.guitars.calibration || rig.guitars.calibration.phase !== "listening") win.guitarsOpen = false }

    // ------------------------------------------------------------------ full board
    Item {
        anchors.fill: parent
        anchors.margins: 22 * win.u
        visible: !win.compact

        RowLayout {
            anchors.fill: parent
            spacing: 22 * win.u

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 18 * win.u

                // Top bar: the bank, then the rig's settings and status on the right.
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 16 * win.u

                    Rectangle {  // bank badge
                        Layout.preferredWidth: 78 * win.u
                        Layout.preferredHeight: 78 * win.u
                        radius: 16 * win.u
                        gradient: Gradient {
                            GradientStop { position: 0; color: win.c.lighter_background }
                            GradientStop { position: 1; color: win.c.dark_background }
                        }
                        border.width: Math.max(2, 2.5 * win.u)
                        border.color: win.st.synced ? win.c.accent : win.c.muted
                        Text {
                            anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 6 * win.u }
                            text: "BANK"
                            color: win.c.dark_foreground
                            font { family: rig.font; pixelSize: 11 * win.u; bold: true; letterSpacing: 2.5 * win.u }
                        }
                        Text {
                            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 2 * win.u }
                            text: win.st.synced ? win.st.bank : "?"
                            color: win.c.accent
                            font { family: rig.font; pixelSize: 50 * win.u; bold: true }
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2 * win.u
                        Text {
                            Layout.fillWidth: true
                            text: win.st.name || win.st.title
                            color: win.c.bright_foreground
                            font { family: rig.font; pixelSize: 34 * win.u; bold: true }  // one size in every bank
                            elide: Text.ElideRight
                        }
                        Text {
                            Layout.fillWidth: true
                            text: win.st.tagline || win.st.subtitle
                            color: win.c.foreground
                            font { family: rig.font; pixelSize: 16 * win.u }
                            elide: Text.ElideRight
                        }
                    }
                    Rectangle {  // VIBE: new presets / albums / banks from a prompt (V)
                        id: vibeBtn
                        Layout.preferredWidth: vibeRow.implicitWidth + 22 * win.u
                        Layout.preferredHeight: vibeRow.implicitHeight + 14 * win.u
                        radius: 8 * win.u
                        readonly property bool busy: !!rig.vibeState.jobs && rig.vibeState.jobs.some(j => j.state === "running")
                        readonly property bool ready: !!rig.vibeState.jobs && rig.vibeState.jobs.some(j => j.state === "done")
                        color: vibeHit.containsMouse ? win.c.lighter_background : Qt.rgba(win.c.magenta.r, win.c.magenta.g, win.c.magenta.b, 0.12)
                        border.width: Math.max(1, win.u)
                        border.color: win.c.magenta
                        Row {
                            id: vibeRow
                            anchors.centerIn: parent
                            spacing: 6 * win.u
                            Text {
                                text: "✦"; color: win.c.magenta; font { family: rig.font; pixelSize: 16 * win.u; bold: true }
                                RotationAnimation on rotation { running: vibeBtn.busy; from: 0; to: 360; duration: 2400; loops: Animation.Infinite }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: vibeBtn.busy ? "VIBING" : vibeBtn.ready ? "READY" : "VIBE"
                                color: win.c.foreground
                                font { family: rig.font; pixelSize: 13 * win.u; bold: true; letterSpacing: 1.5 * win.u }
                            }
                        }
                        MouseArea { id: vibeHit; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.vibeOpen = true }
                    }
                    Rectangle {  // search every bank (/ or Ctrl+K)
                        Layout.preferredWidth: searchRow.implicitWidth + 22 * win.u
                        Layout.preferredHeight: searchRow.implicitHeight + 14 * win.u
                        radius: 8 * win.u
                        color: searchHit.containsMouse ? win.c.lighter_background : "transparent"
                        border.width: Math.max(1, win.u)
                        border.color: win.c.selection
                        Row {
                            id: searchRow
                            anchors.centerIn: parent
                            spacing: 8 * win.u
                            Text { text: "⌕"; color: win.c.accent; font { family: rig.font; pixelSize: 18 * win.u; bold: true } }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: "/"
                                color: win.c.foreground
                                font { family: rig.font; pixelSize: 13 * win.u; bold: true; letterSpacing: 1.5 * win.u }
                            }
                        }
                        MouseArea { id: searchHit; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.openSearch() }
                    }
                    GuitarChip {
                        guitars: rig.guitars; c: win.c; u: win.u; fontFamily: rig.font
                        onClicked: win.guitarsOpen = true
                    }
                    TuningPicker {
                        pitch: win.pitch; c: win.c; u: win.u; fontFamily: rig.font
                        onPicked: st => rig.setTuning(st)
                    }
                    Rectangle {  // rig status pill
                        Layout.preferredWidth: pillRow.implicitWidth + 26 * win.u
                        Layout.preferredHeight: pillRow.implicitHeight + 14 * win.u
                        radius: height / 2
                        color: Qt.rgba(win.engineColor.r, win.engineColor.g, win.engineColor.b, 0.15)
                        border.width: Math.max(1, win.u)
                        border.color: win.engineHue()
                        Row {
                            id: pillRow
                            anchors.centerIn: parent
                            spacing: 8 * win.u
                            Rectangle {
                                anchors.verticalCenter: parent.verticalCenter
                                width: 10 * win.u; height: width; radius: width / 2
                                color: win.engineHue()
                                SequentialAnimation on opacity {  // a live rig breathes
                                    loops: Animation.Infinite; running: win.engine === "live"
                                    NumberAnimation { to: 0.35; duration: 1400; easing.type: Easing.InOutSine }
                                    NumberAnimation { to: 1; duration: 1400; easing.type: Easing.InOutSine }
                                }
                            }
                            Text {
                                text: win.engineText()
                                color: win.engineHue()
                                font { family: rig.font; pixelSize: 14 * win.u; bold: true; letterSpacing: 1.5 * win.u }
                            }
                        }
                    }
                }

                // Now playing: the sound, the record it's after, and its signal path.
                Rectangle {
                    id: heroCard
                    Layout.fillWidth: true
                    Layout.preferredHeight: hero.implicitHeight + 30 * win.u
                    radius: 18 * win.u
                    readonly property color hh: win.hueFor(win.active)
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: Qt.rgba(heroCard.hh.r, heroCard.hh.g, heroCard.hh.b, win.active ? 0.14 : 0.04) }
                        GradientStop { position: 0.55; color: win.c.lighter_background }
                        GradientStop { position: 1; color: win.c.dark_background }
                    }
                    border.width: Math.max(1, win.u)
                    border.color: win.c.selection
                    Rectangle {  // accent bar in the sound's colour
                        anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 12 * win.u }
                        width: 5 * win.u; radius: width / 2
                        color: parent.hh
                        opacity: win.active ? 1 : 0.3
                        Behavior on color { ColorAnimation { duration: 200 } }
                    }
                    ColumnLayout {
                        id: hero
                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 32 * win.u; rightMargin: 20 * win.u }
                        spacing: 8 * win.u
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10 * win.u
                            Text {
                                text: win.st.synced ? "NOW PLAYING" : "PRESS A SCENE OR SONG"
                                color: win.c.dark_foreground
                                font { family: rig.font; pixelSize: 13 * win.u; bold: true; letterSpacing: 3 * win.u }
                            }
                            Repeater {
                                model: win.st.facts
                                Rectangle {
                                    width: factText.implicitWidth + 18 * win.u
                                    height: factText.implicitHeight + 8 * win.u
                                    radius: height / 2
                                    color: win.c.selection
                                    Text {
                                        id: factText
                                        anchors.centerIn: parent
                                        text: modelData
                                        color: win.c.light_foreground
                                        font { family: rig.font; pixelSize: 13 * win.u; bold: true }
                                    }
                                }
                            }
                            Rectangle {  // the rig is pitch shifted: say so next to the key
                                visible: win.shifted
                                width: shiftText.implicitWidth + 18 * win.u
                                height: shiftText.implicitHeight + 8 * win.u
                                radius: height / 2
                                color: Qt.rgba(win.yellow.r, win.yellow.g, win.yellow.b, 0.18)
                                border.width: Math.max(1, win.u)
                                border.color: win.yellow
                                Text {
                                    id: shiftText
                                    anchors.centerIn: parent
                                    text: win.pitch ? win.pitch.name + " · pitch shifted" : ""
                                    color: win.yellow
                                    font { family: rig.font; pixelSize: 13 * win.u; bold: true }
                                }
                            }
                            Item { Layout.fillWidth: true }
                            Text {
                                text: "last · " + win.st.last
                                color: win.c.dark_foreground
                                elide: Text.ElideLeft
                                Layout.maximumWidth: 420 * win.u
                                font { family: rig.font; pixelSize: 13 * win.u }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 16 * win.u
                            Rectangle {  // the record's cover (its slot stays when there's none: nothing jumps)
                                opacity: win.st.cover ? 1 : 0
                                Layout.preferredWidth: 84 * win.u; Layout.preferredHeight: 84 * win.u
                                color: "#000"; radius: 5 * win.u
                                border.width: Math.max(1, win.u); border.color: Qt.rgba(0, 0, 0, 0.6)
                                Image {
                                    anchors { fill: parent; margins: 1 }
                                    source: win.st.cover || ""
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true; smooth: true; mipmap: true
                                    sourceSize.width: 256
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4 * win.u
                                Text {
                                    Layout.fillWidth: true
                                    text: win.active ? win.active.label : (win.st.synced ? "—" : "?")
                                    color: win.active ? win.c.bright_foreground : win.c.muted
                                    font { family: rig.font; pixelSize: 46 * win.u; bold: true }
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    visible: text.length > 0
                                    text: win.st.reference || ""
                                    color: win.c.foreground
                                    font { family: rig.font; pixelSize: 16 * win.u }
                                    elide: Text.ElideRight
                                }
                            }
                        }
                        Pedalboard {
                            Layout.fillWidth: true
                            Layout.topMargin: 6 * win.u
                            chain: win.st.chain; c: win.c; u: win.u; fontFamily: rig.font
                            pulse: win.st.presses; lastSw: win.st.lastSw; tuning: win.st.tuning
                        }
                        // the record's own rig, which the pedalboard above stands in for: one line, so the
                        // card is the same height in every bank (the rest of the line is clipped)
                        Item {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 24 * win.u
                            clip: true
                            opacity: win.st.record ? 1 : 0
                        Row {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 6 * win.u
                            Text {
                                text: "THE RECORD"
                                color: win.c.dark_foreground
                                font { family: rig.font; pixelSize: 12 * win.u; bold: true; letterSpacing: 2.5 * win.u }
                                topPadding: 3 * win.u
                            }
                            Text {
                                visible: !!win.st.record && !!win.st.record.guitar
                                text: win.st.record ? win.st.record.guitar + " ›" : ""
                                color: win.c.light_foreground
                                font { family: rig.font; pixelSize: 13 * win.u; bold: true }
                                topPadding: 2 * win.u
                            }
                            Repeater {
                                model: win.st.record ? win.st.record.chain : []
                                Rectangle {
                                    // documented = solid; reported = dashed-ish (dim border); inferred = dim and italic
                                    readonly property string sure: modelData.sure || "inferred"
                                    width: rc.implicitWidth + 16 * win.u
                                    height: rc.implicitHeight + 6 * win.u
                                    radius: 6 * win.u
                                    color: sure === "documented" ? win.c.selection : "transparent"
                                    border.width: Math.max(1, win.u)
                                    border.color: sure === "documented" ? win.c.selection : win.c.muted
                                    opacity: sure === "inferred" ? 0.7 : 1
                                    Text {
                                        id: rc
                                        anchors.centerIn: parent
                                        text: modelData.name + (modelData.detail ? " · " + modelData.detail : "") + (parent.sure === "documented" ? "" : parent.sure === "reported" ? " ?" : " ~")
                                        color: parent.sure === "documented" ? win.c.light_foreground : win.c.foreground
                                        font { family: rig.font; pixelSize: 12 * win.u; italic: parent.sure === "inferred" }
                                    }
                                }
                            }
                            Text {
                                visible: !!win.st.record && !!win.st.record.right
                                text: win.st.record && win.st.record.right ? "  ·  2nd guitar: " + win.st.record.right.chain.map(x => x.name).join(" › ") : ""
                                color: win.c.dark_foreground
                                font { family: rig.font; pixelSize: 12 * win.u }
                                topPadding: 3 * win.u
                            }
                        }
                        }
                    }
                }

                // The board, as it sits under your feet: SW6-10 + UP on top, SW1-5 + DOWN below,
                // expression pedals on the right.
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    RowLayout {
                        anchors.fill: parent
                        spacing: 14 * win.u

                        // SW1-5: the scenes or songs. The effect switches (SW6-9) are the gear on
                        // the pedalboard above, and the tuner (SW10) is in the top bar.
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: 14 * win.u
                            Repeater {
                                model: win.sw.slice(0, 5)
                                SwitchTile {
                                    Layout.fillWidth: true; Layout.fillHeight: true
                                    Layout.preferredWidth: 100; Layout.preferredHeight: 100
                                    s: modelData; u: win.u; hue: win.hueFor(modelData); pulse: win.st.presses
                                    opacity: win.st.tuning ? 0.35 : 1
                                    onClicked: rig.pressSwitch(modelData.sw)
                                }
                            }
                            ColumnLayout {
                                Layout.fillHeight: true
                                Layout.preferredWidth: 130 * win.u
                                spacing: 14 * win.u
                                BankStep {
                                    Layout.fillWidth: true; Layout.fillHeight: true
                                    up: true; target: win.st.up; u: win.u
                                    onClicked: if (target) rig.loadBank(target.number)
                                }
                                BankStep {
                                    Layout.fillWidth: true; Layout.fillHeight: true
                                    up: false; target: win.st.down; u: win.u
                                    onClicked: if (target) rig.loadBank(target.number)
                                }
                            }
                        }
                        Pedal {
                            Layout.fillHeight: true
                            Layout.preferredWidth: 104 * win.u
                            name: "EXP A"; p: win.st.expA; u: win.u; hue: win.c.magenta
                        }
                        Pedal {
                            Layout.fillHeight: true
                            Layout.preferredWidth: 104 * win.u
                            name: "EXP B"; p: win.st.expB; u: win.u; hue: win.c.accent
                        }
                    }

                }

                // Footer: the FCB link and how to turn the rig off.
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 16 * win.u
                    Text {
                        // No router = the pedal does not reach the rig: the loudest thing in the footer.
                        text: win.status.router === false ? "● FCB ROUTER DOWN: the pedal is not reaching the rig · " + (win.status.routerDetail || "")
                              : win.status.fcb === false ? "● FCB1010 not connected: " + win.status.fcbDetail
                              : win.status.fcb ? "● FCB1010 connected" + (win.status.router ? " · routed" : "") : "● waiting for the FCB1010"
                        color: win.status.router === false || win.status.fcb === false ? win.c.red
                               : win.status.fcb ? win.c.green : win.c.dark_foreground
                        font.bold: win.status.router === false
                        font { family: rig.font; pixelSize: 14 * win.u }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: win.status.warning ? "⚠ " + win.status.warning
                              : win.status.routerWarning ? "⚠ " + win.status.routerWarning
                              : win.pitchLine() || win.status.detail || ""
                        color: win.status.warning || win.status.routerWarning || (win.pitch && win.pitch.phase === "error") ? win.c.orange
                               : win.pitch && win.pitch.phase === "applying" ? win.yellow : win.c.dark_foreground
                        font { family: rig.font; pixelSize: 14 * win.u }
                        elide: Text.ElideRight
                    }
                    Text {
                        text: "click a pedal or press 1–0 · ↑↓ bank · [ ] tuning · T tuner · G guitars · / search · V vibe · close to stop the rig"
                        color: win.c.dark_foreground
                        font { family: rig.font; pixelSize: 14 * win.u }
                    }
                }
            }

            // Setlist: every bank on the board, current one lit (wide tiles only).
            ColumnLayout {
                visible: win.wide
                Layout.preferredWidth: 340 * win.u
                Layout.maximumWidth: 340 * win.u
                Layout.fillHeight: true
                spacing: 8 * win.u
                Text {
                    text: "SETLIST"
                    color: win.c.dark_foreground
                    font { family: rig.font; pixelSize: 15 * win.u; bold: true; letterSpacing: 3 * win.u }
                }
                Repeater {
                    model: win.st.banks
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.maximumHeight: 82 * win.u
                        radius: 10 * win.u
                        color: modelData.current ? win.c.selection : rowHit.containsMouse ? win.c.lighter_background : "transparent"
                        border.width: modelData.current ? Math.max(1, 2 * win.u) : 0
                        border.color: win.c.accent
                        MouseArea {
                            id: rowHit
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: rig.loadBank(modelData.number)
                        }
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 8 * win.u
                            spacing: 12 * win.u
                            Image {  // the bank's record
                                Layout.preferredWidth: 46 * win.u; Layout.preferredHeight: 46 * win.u
                                source: modelData.cover || ""
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true; smooth: true; mipmap: true
                                sourceSize.width: 128
                                opacity: !modelData.cover ? 0 : modelData.current ? 1 : 0.75  // keep the slot: numbers line up
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.name || modelData.title
                                    color: modelData.current ? win.c.bright_foreground : win.c.foreground
                                    font { family: rig.font; pixelSize: 19 * win.u; bold: true }
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.number + " · " + (modelData.tagline || modelData.subtitle)
                                    color: win.c.dark_foreground
                                    font { family: rig.font; pixelSize: 13 * win.u }
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ compact tile
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16 * win.u
        visible: win.compact
        spacing: 8 * win.u

        RowLayout {
            Layout.fillWidth: true
            spacing: 12 * win.u
            Text {
                text: win.st.synced ? win.st.bank : "?"
                color: win.c.accent
                font { family: rig.font; pixelSize: 44 * win.u; bold: true }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Text {
                    Layout.fillWidth: true
                    text: win.st.name || win.st.title
                    color: win.c.bright_foreground
                    font { family: rig.font; pixelSize: 22 * win.u; bold: true }
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: win.st.subtitle
                    color: win.c.foreground
                    font { family: rig.font; pixelSize: 14 * win.u }
                    elide: Text.ElideRight
                }
            }
            Rectangle {
                width: 14 * win.u; height: width; radius: width / 2
                color: win.engineHue()
            }
        }
        Text {
            Layout.fillWidth: true
            Layout.fillHeight: true
            verticalAlignment: Text.AlignVCenter
            text: win.st.tuning ? "TUNER" : win.active ? win.active.label.toUpperCase() : "—"
            color: win.st.tuning ? win.c.yellow : win.hueFor(win.active)
            font { family: rig.font; pixelSize: 80 * win.u; bold: true }
            fontSizeMode: Text.Fit
            minimumPixelSize: 16
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8 * win.u
            TuningPicker {
                pitch: win.pitch; c: win.c; u: win.u; fontFamily: rig.font
                showLabel: false
                onPicked: st => rig.setTuning(st)
            }
            GuitarChip {
                guitars: rig.guitars; c: win.c; u: win.u; fontFamily: rig.font
                showLabel: false
                onClicked: win.guitarsOpen = true
            }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8 * win.u
            Repeater {
                model: win.sw.filter(s => s.kind === "toggle")
                Rectangle {
                    width: chip.implicitWidth + 20 * win.u
                    height: chip.implicitHeight + 10 * win.u
                    radius: height / 2
                    readonly property color hue: win.hueFor(modelData)
                    color: modelData.on ? Qt.rgba(hue.r, hue.g, hue.b, 0.22) : "transparent"
                    border.width: Math.max(1, win.u)
                    border.color: modelData.on ? hue : win.c.selection
                    Text {
                        id: chip
                        anchors.centerIn: parent
                        text: modelData.sw + " " + modelData.label + (modelData.known ? "" : " ?")
                        color: modelData.on ? win.c.bright_foreground : win.c.dark_foreground
                        font { family: rig.font; pixelSize: 15 * win.u; bold: modelData.on }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ vibe
    VibePanel {
        id: vibePanel
        anchors.fill: parent
        visible: win.vibeOpen
        c: win.c; u: win.compact ? win.u * 0.9 : win.u * 1.1; fontFamily: rig.font
        onClose: win.vibeOpen = false
    }

    // ------------------------------------------------------------------ search
    SearchPanel {
        id: searchPanel
        anchors.fill: parent
        visible: win.searchOpen
        c: win.c; u: win.compact ? win.u * 0.9 : win.u * 1.1; fontFamily: rig.font
        onClose: win.searchOpen = false
    }

    // ------------------------------------------------------------------ the tuner (SW10)
    TunerView {
        anchors.fill: parent
        visible: !!rig.tunerState.on
        t: rig.tunerState; c: win.c; u: win.u; fontFamily: rig.font
        compact: win.compact
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
    }

    // ------------------------------------------------------------------ guitars + calibration
    GuitarPanel {
        id: guitarPanel
        anchors.fill: parent
        visible: win.guitarsOpen
        guitars: rig.guitars; c: win.c; u: win.compact ? win.u * 0.8 : win.u * 1.15; fontFamily: rig.font
        onClose: win.guitarsOpen = false
    }

    // ------------------------------------------------------------------ start / stop / error
    Rectangle {
        anchors.fill: parent
        visible: win.engine === "starting" || win.engine === "stopping" || win.engine === "error"
        color: Qt.rgba(win.dim.r, win.dim.g, win.dim.b, 0.88)
        Column {
            anchors.centerIn: parent
            width: parent.width * 0.8
            spacing: 18 * win.u
            Rectangle {  // a slow spinner, only while starting or stopping
                anchors.horizontalCenter: parent.horizontalCenter
                visible: win.engine !== "error"
                width: 54 * win.u; height: width; radius: width / 2
                color: "transparent"
                border.width: Math.max(2, 5 * win.u)
                border.color: win.c.selection
                Rectangle {
                    width: parent.border.width * 1.6; height: width; radius: width / 2
                    color: win.engineHue()
                    x: parent.width / 2 - width / 2 + (parent.width / 2 - parent.border.width / 2) * Math.cos(spin.angle)
                    y: parent.height / 2 - height / 2 + (parent.height / 2 - parent.border.width / 2) * Math.sin(spin.angle)
                }
                QtObject { id: spin; property real angle: 0 }
                NumberAnimation {
                    target: spin; property: "angle"; from: 0; to: 2 * Math.PI; duration: 1100
                    loops: Animation.Infinite
                    running: win.engine === "starting" || win.engine === "stopping"
                }
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: win.engineText()
                color: win.engineHue()
                font { family: rig.font; pixelSize: 34 * win.u; bold: true; letterSpacing: 3 * win.u }
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: (win.status.detail || "") + (win.engine === "error" ? "\n\nClose the window to quit." : "")
                color: win.c.foreground
                font { family: rig.font; pixelSize: 20 * win.u }
            }
        }
    }
}
