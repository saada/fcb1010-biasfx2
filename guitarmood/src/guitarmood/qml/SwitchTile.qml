import QtQuick

// One FCB1010 footswitch: number, what it does in this bank, and whether it is on.
Rectangle {
    id: tile
    property var s: ({})
    property real u: 1
    property color hue: rig.colors.accent
    readonly property var c: rig.colors
    readonly property bool on: s.on === true
    readonly property bool known: s.known !== false
    readonly property bool empty: s.kind === "empty"
    readonly property bool isScene: s.kind === "scene" || s.kind === "song"

    radius: 12 * u
    signal clicked()
    scale: hit.pressed ? 0.97 : 1
    Behavior on scale { NumberAnimation { duration: 80 } }

    MouseArea {
        id: hit
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: tile.clicked()
    }
    Rectangle {  // hover sheen
        anchors.fill: parent
        radius: parent.radius
        color: rig.colors.foreground
        opacity: hit.containsMouse ? 0.06 : 0
    }
    // Pressed (from the pedal or the screen): a flash in the switch's colour. `pulse` is the rig's
    // press counter, so every press flashes the switch it landed on, even the same one twice.
    property int pulse: 0
    onPulseChanged: if (s.last) flash.restart()
    Rectangle {
        id: glare
        anchors.fill: parent
        radius: parent.radius
        color: tile.hue
        opacity: 0
        z: 2
        NumberAnimation on opacity { id: flash; running: false; from: 0.45; to: 0; duration: 420; easing.type: Easing.OutCubic }
    }

    gradient: Gradient {
        GradientStop { position: 0; color: tile.on ? Qt.rgba(tile.hue.r, tile.hue.g, tile.hue.b, 0.30) : tile.c.lighter_background }
        GradientStop { position: 1; color: tile.on ? Qt.rgba(tile.hue.r, tile.hue.g, tile.hue.b, 0.08) : tile.c.dark_background }
    }
    Rectangle {  // lit: a bar along the bottom edge, like a lit stomp's LED strip
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 10 * tile.u }
        height: 4 * tile.u
        radius: height / 2
        color: tile.hue
        opacity: tile.on ? 0.9 : 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
    }
    border.width: on ? Math.max(2, 3 * u) : Math.max(1, u)
    border.color: on ? hue : (known ? c.selection : c.muted)
    opacity: empty ? 0.35 : 1

    // Footswitch number, like the silkscreen on the board.
    Text {
        anchors { left: parent.left; top: parent.top; margins: 12 * tile.u }
        text: "SW" + tile.s.sw
        color: tile.on ? tile.hue : tile.c.dark_foreground
        font { family: rig.font; pixelSize: 15 * tile.u; bold: true; letterSpacing: 1.5 * tile.u }
    }

    // LED: lit = on; hollow = the rig can't know until the next press.
    Rectangle {
        id: led
        anchors { right: parent.right; top: parent.top; margins: 13 * tile.u }
        width: 18 * tile.u; height: width; radius: width / 2
        color: tile.on ? tile.hue : "transparent"
        border.width: Math.max(1, 2 * tile.u)
        border.color: tile.on ? tile.hue : tile.c.muted
        Rectangle {  // glow
            anchors.centerIn: parent
            visible: tile.on
            width: parent.width * 2.2; height: width; radius: width / 2
            color: Qt.rgba(tile.hue.r, tile.hue.g, tile.hue.b, 0.25)
            z: -1
        }
        Text {
            anchors.centerIn: parent
            visible: !tile.known
            text: "?"
            color: tile.c.muted
            font { family: rig.font; pixelSize: 13 * tile.u; bold: true }
        }
    }

    // the record's cover, like a sleeve in the tile's upper half
    Rectangle {
        id: sleeve
        visible: !!tile.s.cover
        readonly property real side: Math.min(tile.width - 28 * tile.u, tile.height * 0.5)
        width: side; height: side
        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 34 * tile.u }
        color: "#000"
        radius: 4 * tile.u
        border.width: Math.max(1, (tile.on ? 2 : 1) * tile.u)
        border.color: tile.on ? tile.hue : Qt.rgba(0, 0, 0, 0.6)
        opacity: tile.on ? 1 : 0.82
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Image {
            anchors { fill: parent; margins: parent.border.width }
            source: tile.s.cover || ""
            fillMode: Image.PreserveAspectCrop
            asynchronous: true; smooth: true; mipmap: true
            sourceSize.width: 512
        }
    }
    Column {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 14 * tile.u; bottomMargin: 20 * tile.u }
        spacing: 4 * tile.u
        Text {
            width: parent.width
            text: tile.s.label || ""
            color: tile.on ? tile.c.bright_foreground : (tile.known ? tile.c.foreground : tile.c.dark_foreground)
            height: tile.s.cover ? Math.max(tile.height - sleeve.side - 104 * tile.u, 24 * tile.u) : tile.height * 0.34
            verticalAlignment: Text.AlignBottom
            font { family: rig.font; pixelSize: (tile.isScene ? 38 : 34) * tile.u; bold: true }
            wrapMode: Text.WordWrap
            fontSizeMode: Text.Fit  // a long song name shrinks onto two lines instead of eliding
            minimumPixelSize: 12
            lineHeight: 0.95
        }
        Text {
            width: parent.width
            text: tile.s.detail || ""
            visible: text.length > 0
            color: tile.on ? tile.hue : tile.c.dark_foreground
            font { family: rig.font; pixelSize: Math.min(19 * tile.u, tile.height * 0.1) }
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }
    }
}
