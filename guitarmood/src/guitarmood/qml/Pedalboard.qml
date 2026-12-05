import QtQuick

// The signal path drawn as real gear, left to right, cabled together: the guitar, stompboxes
// with their recorded knob settings, a wah, the amp head, the cab, and the time-based effects.
// Lit = in the sound now (LED on); bypassed = dimmed, LED dark; "?" = unknown until the next
// press. Colours are the real pedals' and amps' (gear.py), so a TS9 is green. It shrinks to fit.
Item {
    id: board
    required property var chain   // rig.state.chain (each entry has .gear)
    required property var c
    required property real u
    required property string fontFamily
    property int pulse: 0      // the rig's press counter: a press flashes the gear it landed on
    property int lastSw: 0     // the footswitch that press was
    property bool tuning: false
    readonly property real h: 124 * u
    // One size everywhere: a pedal is the same size in every bank, however long the chain. A chain
    // longer than the card scrolls sideways (wheel or drag), with a fade at the edge that hides.
    readonly property real fit: 1.2
    implicitHeight: (h + 10 * u) * fit + 4 * u
    clip: true

    // ---------------------------------------------------------------- parts
    component Knob: Item {
        id: knob
        property real value: 5     // 0..10
        property string name
        property string text
        property color cap: "#111"
        property color ink: "#eee"
        property real size: 22 * board.u
        width: Math.max(size, label.implicitWidth); height: size + label.implicitHeight + 2 * board.u
        Rectangle {
            id: dial
            anchors.horizontalCenter: parent.horizontalCenter
            width: knob.size; height: width; radius: width / 2
            gradient: Gradient {
                GradientStop { position: 0; color: Qt.lighter(knob.cap, 1.8) }
                GradientStop { position: 1; color: knob.cap }
            }
            border.width: Math.max(1, board.u)
            border.color: Qt.darker(knob.cap, 1.6)
            Rectangle {  // the pointer: 7 o'clock (0) to 5 o'clock (10)
                width: Math.max(1.5, 2 * board.u); height: dial.height * 0.42
                radius: width / 2
                color: knob.ink
                x: dial.width / 2 - width / 2; y: dial.height * 0.08
                transform: Rotation { origin.x: width / 2; origin.y: dial.height * 0.42; angle: -135 + knob.value * 27 }
            }
        }
        Text {
            id: label
            anchors { top: dial.bottom; horizontalCenter: parent.horizontalCenter; topMargin: 1 * board.u }
            text: knob.name
            color: knob.ink
            opacity: 0.85
            font { family: board.fontFamily; pixelSize: 8 * board.u; bold: true }
        }
    }

    component Led: Rectangle {
        property bool lit: false
        property bool unknown: false
        property color hue: "#ff3b30"
        width: 9 * board.u; height: width; radius: width / 2
        color: lit ? hue : Qt.darker(hue, 3.2)
        border.width: Math.max(1, 0.8 * board.u)
        border.color: Qt.darker(hue, 2)
        Rectangle {
            anchors.centerIn: parent
            visible: parent.lit
            width: parent.width * 2.6; height: width; radius: width / 2
            color: Qt.rgba(parent.hue.r, parent.hue.g, parent.hue.b, 0.3)
            z: -1
        }
        Text {
            anchors.centerIn: parent
            visible: parent.unknown
            text: "?"
            color: "white"
            font { family: board.fontFamily; pixelSize: 8 * board.u; bold: true }
        }
    }

    component Cable: Item {  // a patch cable between two pieces of gear
        width: 12 * board.u; height: board.h
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width; height: 5 * board.u; radius: height / 2
            color: "#1a1a1a"
            border.width: Math.max(1, board.u * 0.6)
            border.color: "#3a3a3a"
        }
    }

    // ---------------------------------------------------------------- the board
    Flickable {
        id: scroller
        anchors.fill: parent
        contentWidth: row.implicitWidth * board.fit
        contentHeight: height
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentWidth > width
        WheelHandler {  // the mouse wheel scrolls the chain sideways
            enabled: scroller.interactive
            onWheel: event => scroller.contentX = Math.max(0, Math.min(scroller.contentWidth - scroller.width,
                                                                       scroller.contentX - (event.angleDelta.y || event.angleDelta.x)))
        }
    Row {
        id: row
        y: 8 * board.u * board.fit
        scale: board.fit
        transformOrigin: Item.TopLeft
        Repeater {
            model: board.chain || []
            Item {
              id: slotBox
              width: slot.implicitWidth; height: board.h
              readonly property real cableW: index > 0 ? 12 * board.u : 0
              // The gear IS the footswitch: click it to stomp (the same messages as the FCB), and a
              // press from either flashes it. Its switch number sits on top, like tape on a board.
              MouseArea {
                  id: stompHit
                  x: slotBox.cableW; width: parent.width - slotBox.cableW; height: parent.height
                  enabled: modelData.sw > 0 && (!board.tuning || modelData.role === "tuner")
                  hoverEnabled: true
                  cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                  onClicked: rig.pressSwitch(modelData.sw)
                  z: 5
              }
              Rectangle {  // hover sheen + press flash, over the gear
                  x: slotBox.cableW; width: parent.width - slotBox.cableW; height: parent.height
                  radius: 10 * board.u
                  color: "white"
                  opacity: stompHit.containsMouse ? 0.07 : 0
                  z: 4
                  NumberAnimation on opacity { id: flashAnim; running: false; from: 0.5; to: 0; duration: 450; easing.type: Easing.OutCubic }
                  Connections {
                      target: board
                      function onPulseChanged() { if (modelData.sw > 0 && modelData.sw === board.lastSw) flashAnim.restart() }
                  }
              }
              Rectangle {  // the switch number
                  visible: modelData.sw > 0
                  z: 6
                  x: slotBox.cableW + (parent.width - slotBox.cableW - width) / 2
                  y: -height * 0.35
                  width: swText.implicitWidth + 10 * board.u; height: swText.implicitHeight + 4 * board.u
                  radius: height / 2
                  color: slot.on ? board.c.accent : board.c.background
                  border.width: Math.max(1, board.u)
                  border.color: slot.on ? board.c.accent : board.c.muted
                  Text {
                      id: swText
                      anchors.centerIn: parent
                      text: "SW" + modelData.sw
                      color: slot.on ? board.c.background : board.c.foreground
                      font { family: board.fontFamily; pixelSize: 10 * board.u; bold: true; letterSpacing: 0.5 * board.u }
                  }
              }
            Row {
                id: slot
                readonly property var g: modelData.gear || ({})
                readonly property bool on: modelData.on === true
                readonly property bool unknown: modelData.on === null || modelData.on === undefined
                readonly property real dim: on || unknown ? 1 : 0.45
                Cable { visible: index > 0 }

                // the guitar, lying on the board with its cable into the first pedal
                Rectangle {
                    visible: slot.g.type === "jack"
                    width: visible ? 236 * board.u : 0; height: board.h
                    radius: 12 * board.u
                    color: board.c.lighter_background
                    border.width: Math.max(1, 1.5 * board.u)
                    border.color: board.c.yellow
                    GuitarArt {
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 4 * board.u; topMargin: 2 * board.u }
                        height: parent.height * 0.62
                        horizontal: true
                        look: slot.g.look || ({})
                        image: slot.g.image || ""
                    }
                    Text {
                        anchors { left: parent.left; bottom: parent.bottom; margins: 9 * board.u }
                        width: parent.width * 0.62
                        text: slot.g.model || ""
                        color: board.c.bright_foreground
                        elide: Text.ElideRight
                        font { family: board.fontFamily; pixelSize: 13 * board.u; bold: true }
                    }
                    Text {
                        anchors { right: parent.right; bottom: parent.bottom; margins: 9 * board.u }
                        horizontalAlignment: Text.AlignRight
                        width: parent.width * 0.36
                        text: slot.g.sub || ""
                        color: board.c.yellow
                        elide: Text.ElideRight
                        font { family: board.fontFamily; pixelSize: 11 * board.u; bold: true }
                    }
                }

                // a stompbox
                Rectangle {
                    id: stomp
                    visible: slot.g.type === "stomp"
                    width: visible ? 88 * board.u : 0; height: board.h
                    radius: 10 * board.u
                    opacity: slot.dim
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.lighter(slot.g.body || "#555", 1.18) }
                        GradientStop { position: 1; color: Qt.darker(slot.g.body || "#555", 1.25) }
                    }
                    border.width: Math.max(1, (slot.on ? 2 : 1) * board.u)
                    border.color: slot.on ? board.c.bright_foreground : Qt.darker(slot.g.body || "#555", 1.6)
                    Behavior on opacity { NumberAnimation { duration: 160 } }
                    Row {  // knobs along the top
                        anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 7 * board.u }
                        spacing: 3 * board.u
                        Repeater {
                            model: slot.g.knobs || []
                            Knob {
                                value: modelData.value; name: modelData.name.toUpperCase()
                                cap: "#151515"; ink: slot.g.ink || "#eee"
                                size: (slot.g.knobs.length > 3 ? 15 : 19) * board.u
                            }
                        }
                    }
                    Led {
                        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 52 * board.u }
                        lit: slot.on; unknown: slot.unknown
                    }
                    Rectangle {  // a tuner's LED meter (flat · in tune · sharp)
                        visible: !!slot.g.meter
                        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 12 * board.u }
                        width: parent.width - 16 * board.u; height: 30 * board.u
                        radius: 4 * board.u
                        color: "#0c0c0e"
                        border.width: Math.max(1, board.u); border.color: "#444"
                        Row {
                            anchors.centerIn: parent
                            spacing: 2.5 * board.u
                            Repeater {
                                model: 9
                                Rectangle {
                                    width: 4.5 * board.u; height: (index === 4 ? 16 : 11) * board.u
                                    anchors.verticalCenter: parent.verticalCenter
                                    radius: 1.5 * board.u
                                    color: index === 4 ? "#36d66b" : index < 4 ? "#e0453a" : "#e0453a"
                                    opacity: slot.on ? (index === 4 ? 1 : 0.55) : 0.18
                                }
                            }
                        }
                    }
                    Column {
                        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 64 * board.u }
                        width: parent.width - 10 * board.u
                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            text: slot.g.model || ""
                            color: slot.g.ink || "#eee"
                            elide: Text.ElideRight
                            font { family: board.fontFamily; pixelSize: 12 * board.u; bold: true }
                        }
                        Text {
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            visible: text.length > 0
                            text: slot.g.brand || slot.g.sub || ""
                            color: slot.g.ink || "#eee"
                            opacity: 0.75
                            elide: Text.ElideRight
                            font { family: board.fontFamily; pixelSize: 8.5 * board.u; letterSpacing: 1 * board.u }
                        }
                    }
                    Rectangle {  // the footswitch
                        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 8 * board.u }
                        width: 24 * board.u; height: width; radius: width / 2
                        gradient: Gradient {
                            GradientStop { position: 0; color: "#e8e8e8" }
                            GradientStop { position: 1; color: "#8a8a8a" }
                        }
                        border.width: Math.max(1, board.u)
                        border.color: "#555"
                    }
                }

                // a wah: the treadle, tilted to EXP A's position
                Rectangle {
                    visible: slot.g.type === "wah"
                    width: visible ? 64 * board.u : 0; height: board.h
                    radius: 10 * board.u
                    opacity: slot.dim
                    color: slot.g.body || "#1b1b1b"
                    border.width: Math.max(1, (slot.on ? 2 : 1) * board.u)
                    border.color: slot.on ? board.c.magenta : "#3a3a3a"
                    Rectangle {  // the rubber treadle
                        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 10 * board.u }
                        width: parent.width - 18 * board.u; height: parent.height - 44 * board.u
                        radius: 6 * board.u
                        color: "#2c2c2c"
                        border.width: Math.max(1, board.u); border.color: "#444"
                        Repeater {
                            model: 6
                            Rectangle { x: 6 * board.u; width: parent.width - 12 * board.u; height: 2 * board.u; y: 8 * board.u + index * (parent.height - 16 * board.u) / 6; color: "#3c3c3c" }
                        }
                    }
                    Led { anchors { right: parent.right; bottom: parent.bottom; margins: 9 * board.u } lit: slot.on; hue: "#ff3b30" }
                    Column {  // its name, and for the whammy the pitch it's at now
                        anchors { left: parent.left; bottom: parent.bottom; margins: 7 * board.u }
                        Text {
                            visible: slot.g.model === "Whammy"
                            text: rig.pedals && rig.pedals.expA && rig.pedals.expA.readout ? rig.pedals.expA.readout : ""  // live pitch
                            color: "#f5f5f5"
                            font { family: board.fontFamily; pixelSize: 10 * board.u; bold: true }
                        }
                        Text {
                            text: (slot.g.model || "Wah").toUpperCase()
                            color: slot.g.ink || "#d8d8d8"
                            font { family: board.fontFamily; pixelSize: (slot.g.model === "Whammy" ? 9 : 11) * board.u; bold: true; letterSpacing: 1.2 * board.u }
                        }
                    }
                }

                // an amp head
                Item {
                    visible: slot.g.type === "amp"
                    width: visible ? 186 * board.u : 0; height: board.h
                    opacity: slot.dim
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width; height: 100 * board.u
                        radius: 8 * board.u
                        color: slot.g.body || "#1a1a1a"
                        border.width: Math.max(1, (slot.on ? 2 : 1) * board.u)
                        border.color: slot.on ? board.c.accent : "#333"
                        Rectangle {  // the control panel
                            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 7 * board.u }
                            height: 46 * board.u
                            radius: 4 * board.u
                            color: slot.g.panel || "#3a3a3a"
                            Row {
                                anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 8 * board.u }
                                spacing: 6 * board.u
                                Repeater {
                                    model: slot.g.knobs || []
                                    Knob {
                                        value: modelData.value; name: modelData.name.toUpperCase()
                                        cap: "#121212"; ink: slot.g.ink || "#eee"
                                        size: 19 * board.u
                                    }
                                }
                            }
                            Led { anchors { right: parent.right; verticalCenter: parent.verticalCenter; rightMargin: 10 * board.u } lit: slot.on; hue: "#ff2a1a" }
                        }
                        Text {  // the logo
                            anchors { left: parent.left; top: parent.top; leftMargin: 10 * board.u; topMargin: 7 * board.u }
                            text: slot.g.brand || "AMP"
                            color: slot.g.logo || "#e0e0e0"
                            font { family: board.fontFamily; pixelSize: 13 * board.u; bold: true; italic: slot.g.brand === "Marshall" || slot.g.brand === "Fender" }
                        }
                        Column {
                            anchors { right: parent.right; top: parent.top; rightMargin: 10 * board.u; topMargin: 6 * board.u; left: parent.left; leftMargin: 78 * board.u }
                            Text {
                                width: parent.width; horizontalAlignment: Text.AlignRight
                                text: slot.g.model || ""
                                color: "#e8e8e8"; elide: Text.ElideRight
                                font { family: board.fontFamily; pixelSize: 12 * board.u; bold: true }
                            }
                            Text {
                                width: parent.width; horizontalAlignment: Text.AlignRight
                                text: (modelData.side ? "right · " : "") + (slot.g.sub || "")
                                color: "#a8a8a8"; elide: Text.ElideRight
                                font { family: board.fontFamily; pixelSize: 9 * board.u }
                            }
                        }
                    }
                }

                // a cab: grille and speakers
                Rectangle {
                    visible: slot.g.type === "cab"
                    width: visible ? 98 * board.u : 0; height: board.h
                    radius: 8 * board.u
                    opacity: slot.dim
                    color: "#161616"
                    border.width: Math.max(1, (slot.on ? 2 : 1) * board.u)
                    border.color: slot.on ? board.c.accent : "#333"
                    Rectangle {
                        id: grille
                        anchors { fill: parent; margins: 7 * board.u; bottomMargin: 26 * board.u }
                        radius: 4 * board.u
                        color: slot.g.body || "#2a2a2a"
                        Grid {
                            anchors.centerIn: parent
                            columns: 2; spacing: 6 * board.u
                            Repeater {
                                model: slot.g.speakers || 4
                                Rectangle {
                                    width: Math.min(grille.width, grille.height * (slot.g.speakers === 2 ? 2 : 1)) / 2 - 8 * board.u
                                    height: width; radius: width / 2
                                    color: Qt.rgba(0, 0, 0, 0.22)
                                    border.width: Math.max(1, board.u); border.color: Qt.rgba(0, 0, 0, 0.35)
                                    Rectangle { anchors.centerIn: parent; width: parent.width * 0.3; height: width; radius: width / 2; color: Qt.rgba(0, 0, 0, 0.3) }
                                }
                            }
                        }
                    }
                    Text {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 6 * board.u }
                        horizontalAlignment: Text.AlignHCenter
                        text: (modelData.side ? "R · " : "") + (slot.g.model || "") + (slot.g.sub ? " · " + slot.g.sub : "")
                        color: "#cfcfcf"; elide: Text.ElideRight
                        font { family: board.fontFamily; pixelSize: 9 * board.u; bold: true }
                    }
                }
            }
            }
        }
    }
    }
    Rectangle {  // more chain to the right
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: 48 * board.u
        visible: scroller.contentX + scroller.width < scroller.contentWidth - 2
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 1; color: board.c.background }
        }
        Text { anchors { right: parent.right; verticalCenter: parent.verticalCenter; rightMargin: 4 * board.u }
               text: "›"; color: board.c.foreground; font { family: board.fontFamily; pixelSize: 26 * board.u; bold: true } }
    }
    Rectangle {  // more chain to the left
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
        width: 48 * board.u
        visible: scroller.contentX > 2
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: board.c.background }
            GradientStop { position: 1; color: "transparent" }
        }
    }
}
