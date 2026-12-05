import QtQuick
import QtQuick.Layouts

// Find any preset across the banks: type a song, artist, album, year or bank; Enter loads that
// bank and presses that switch, exactly as the pedal would. / or Ctrl+K opens it, Esc closes.
Rectangle {
    id: panel
    required property var c
    required property real u
    required property string fontFamily
    property var index: []
    readonly property bool typing: field.activeFocus
    property int pick: 0
    signal close()

    color: Qt.rgba(c.darker_background.r, c.darker_background.g, c.darker_background.b, 0.9)
    MouseArea { anchors.fill: parent; onClicked: panel.close() }

    function open() {
        index = rig.searchIndex()
        field.text = ""
        pick = 0
        field.forceActiveFocus()
    }
    // every word must appear somewhere (song, artist, album, year, bank, preset, reference)
    readonly property var hits: {
        const words = field.text.toLowerCase().split(/\s+/).filter(w => w.length > 0)
        const all = index || []
        if (!words.length) return all
        return all.filter(e => words.every(w => e.text.indexOf(w) >= 0))
                  .sort((a, b) => (b.label.toLowerCase().indexOf(words[0]) === 0) - (a.label.toLowerCase().indexOf(words[0]) === 0))
    }
    function go(i) {
        const e = hits[i]
        if (!e) return
        rig.pressAt(e.bank, e.sw)
        panel.close()
    }

    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.08
        width: Math.min(parent.width - 40 * panel.u, 900 * panel.u)
        height: Math.min(parent.height * 0.84, col.implicitHeight + 32 * panel.u)
        radius: 16 * panel.u
        color: panel.c.background
        border.width: Math.max(1, 2 * panel.u)
        border.color: panel.c.accent
        MouseArea { anchors.fill: parent }

        ColumnLayout {
            id: col
            anchors { fill: parent; margins: 16 * panel.u }
            spacing: 10 * panel.u

            Rectangle {  // the query
                Layout.fillWidth: true
                Layout.preferredHeight: 56 * panel.u
                radius: 10 * panel.u
                color: panel.c.lighter_background
                border.width: Math.max(1, panel.u)
                border.color: panel.c.selection
                Text {
                    id: glass
                    anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 16 * panel.u }
                    text: "⌕"
                    color: panel.c.accent
                    font { family: panel.fontFamily; pixelSize: 26 * panel.u; bold: true }
                }
                TextInput {
                    id: field
                    objectName: "searchField"
                    anchors { left: glass.right; right: count.left; verticalCenter: parent.verticalCenter; leftMargin: 12 * panel.u; rightMargin: 12 * panel.u }
                    color: panel.c.bright_foreground
                    font { family: panel.fontFamily; pixelSize: 24 * panel.u }
                    clip: true
                    onTextChanged: panel.pick = 0
                    Keys.onDownPressed: panel.pick = Math.min(panel.pick + 1, panel.hits.length - 1)
                    Keys.onUpPressed: panel.pick = Math.max(panel.pick - 1, 0)
                    Keys.onReturnPressed: panel.go(panel.pick)
                    Keys.onEnterPressed: panel.go(panel.pick)
                    Keys.onEscapePressed: panel.close()
                    Text {
                        visible: !field.text
                        anchors.verticalCenter: parent.verticalCenter
                        text: "song, artist, album, year or bank…"
                        color: panel.c.dark_foreground
                        font: field.font
                    }
                }
                Text {
                    id: count
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter; rightMargin: 16 * panel.u }
                    text: panel.hits.length + " / " + (panel.index ? panel.index.length : 0)
                    color: panel.c.dark_foreground
                    font { family: panel.fontFamily; pixelSize: 14 * panel.u }
                }
            }

            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredHeight: Math.min(contentHeight, 560 * panel.u)
                clip: true
                model: panel.hits
                currentIndex: panel.pick
                spacing: 4 * panel.u
                onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    readonly property bool on: index === panel.pick
                    width: list.width
                    height: 64 * panel.u
                    radius: 10 * panel.u
                    color: on ? panel.c.selection : rowHit.containsMouse ? panel.c.lighter_background : "transparent"
                    border.width: on ? Math.max(1, 2 * panel.u) : 0
                    border.color: panel.c.accent
                    MouseArea {
                        id: rowHit
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onEntered: panel.pick = index
                        onClicked: panel.go(index)
                    }
                    RowLayout {
                        anchors { fill: parent; margins: 7 * panel.u }
                        spacing: 14 * panel.u
                        Rectangle {
                            Layout.preferredWidth: 50 * panel.u; Layout.preferredHeight: 50 * panel.u
                            color: panel.c.dark_background; radius: 4 * panel.u
                            Image {
                                anchors.fill: parent
                                source: modelData.cover || ""
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true; smooth: true; mipmap: true
                                sourceSize.width: 128
                            }
                            Text {
                                anchors.centerIn: parent
                                visible: !modelData.cover
                                text: "♪"
                                color: panel.c.muted
                                font { family: panel.fontFamily; pixelSize: 22 * panel.u }
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1 * panel.u
                            Text {
                                Layout.fillWidth: true
                                text: modelData.label + (modelData.kind === "scene" ? "  · scene" : "")
                                color: panel.c.bright_foreground
                                elide: Text.ElideRight
                                font { family: panel.fontFamily; pixelSize: 19 * panel.u; bold: true }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.artist ? modelData.artist + " · " + modelData.album + (modelData.year ? " (" + modelData.year + ")" : "")
                                                       : modelData.detail
                                color: panel.c.foreground
                                elide: Text.ElideRight
                                font { family: panel.fontFamily; pixelSize: 14 * panel.u }
                            }
                        }
                        Column {  // where it lives on the board
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                            Text {
                                anchors.right: parent.right
                                text: modelData.bankName
                                color: panel.c.accent
                                font { family: panel.fontFamily; pixelSize: 14 * panel.u; bold: true }
                            }
                            Text {
                                anchors.right: parent.right
                                text: "bank " + modelData.bank + " · SW" + modelData.sw
                                color: panel.c.dark_foreground
                                font { family: panel.fontFamily; pixelSize: 12 * panel.u }
                            }
                        }
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: "↑↓ choose · Enter load · Esc close"
                horizontalAlignment: Text.AlignRight
                color: panel.c.dark_foreground
                font { family: panel.fontFamily; pixelSize: 12 * panel.u }
            }
        }
    }
}
