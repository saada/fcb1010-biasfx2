import QtQuick
import QtQuick.Shapes

// A guitar, drawn: the profile's `look` (shape, finish colours, hardware) as a vector
// silhouette, neck up. "superstrat" = a JP-style double cut with a 4+3 headstock; "headless" =
// a Strandberg-style body with no headstock. A photo (the profile's `image`, or
// ~/.config/guitarmood/guitars/<id>.png / .jpg) replaces the drawing when there is one.
Item {
    id: art
    property var look: ({})
    property string image: ""      // file URL of a photo, or ""
    property bool horizontal: false  // lying on its side, body left, headstock right
    readonly property bool headless: look && look.shape === "headless"
    readonly property var colors: look && look.colors && look.colors.length === 3 ? look.colors : ["#7a7a86", "#4a4a55", "#24242a"]
    readonly property color hardware: look && look.hardware ? look.hardware : "#bdbdbd"
    implicitWidth: horizontal ? 100 : 50; implicitHeight: horizontal ? 50 : 100

    Item {  // the guitar upright; turned on its side when horizontal
      id: frame
      width: art.horizontal ? art.height : art.width
      height: art.horizontal ? art.width : art.height
      anchors.centerIn: parent
      rotation: art.horizontal ? 90 : 0

    Image {
        anchors.fill: parent
        visible: art.image !== ""
        source: art.image
        fillMode: Image.PreserveAspectFit
        smooth: true; mipmap: true
        asynchronous: true
    }

    // the drawing lives in a 100 x 200 box, scaled to fit
    Item {
        visible: art.image === ""
        width: 100; height: 200
        anchors.centerIn: parent
        scale: Math.min(frame.width / 100, frame.height / 200)

        // neck (behind the body)
        Rectangle { x: 43; y: art.headless ? 14 : 22; width: 14; height: 100; radius: 2; color: "#c9925a"
            Rectangle { anchors { left: parent.left; right: parent.right; top: parent.top; bottom: parent.bottom; leftMargin: 1.5; rightMargin: 1.5 } color: "#6b4a2e" }  // fretboard
            Repeater { model: 12; Rectangle { x: 1.5; width: 11; height: 0.8; y: 6 + index * 7.5; color: "#d8d8d8"; opacity: 0.8 } }
        }
        // headstock (4+3) or the headless tuner block
        Shape {
            visible: !art.headless
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeWidth: 0
                fillColor: art.colors[2]
                startX: 42; startY: 24
                PathLine { x: 38; y: 4 }
                PathCubic { x: 64; y: 2; control1X: 44; control1Y: -2; control2X: 58; control2Y: -2 }
                PathLine { x: 58; y: 24 }
                PathLine { x: 42; y: 24 }
            }
        }
        Repeater {  // tuner pegs, 4 + 3
            model: art.headless ? 0 : 7
            Rectangle {
                width: 4; height: 4; radius: 2; color: art.hardware
                x: index < 4 ? 34 : 62
                y: index < 4 ? 4 + index * 5 : 6 + (index - 4) * 5
            }
        }
        Rectangle { visible: art.headless; x: 41; y: 10; width: 18; height: 6; radius: 1.5; color: art.hardware }

        // the body, in its finish (a burst = light centre to dark edge)
        Shape {
            id: body
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer  // vector at any scale: crisp, no texture
            ShapePath {
                strokeColor: Qt.darker(art.colors[2], 1.4)
                strokeWidth: 1.2
                fillGradient: RadialGradient {
                    centerX: 50; centerY: 160; centerRadius: 52
                    focalX: 46; focalY: 156
                    GradientStop { position: 0.0; color: art.colors[0] }
                    GradientStop { position: 0.55; color: art.colors[1] }
                    GradientStop { position: 1.0; color: art.colors[2] }
                }
                startX: 50; startY: 197
                // left (treble) side up to the lower horn
                PathCubic { x: 9; y: 161; control1X: 20; control1Y: 197; control2X: 6; control2Y: 182 }
                PathCubic { x: art.headless ? 17 : 15; y: 127; control1X: 11; control1Y: 146; control2X: 20; control2Y: 140 }
                PathCubic { x: art.headless ? 29 : 17; y: art.headless ? 103 : 91; control1X: 10; control1Y: 115; control2X: art.headless ? 18 : 8; control2Y: art.headless ? 101 : 99 }
                PathCubic { x: 39; y: 113; control1X: art.headless ? 35 : 24; control1Y: art.headless ? 104 : 86; control2X: art.headless ? 37 : 31; control2Y: art.headless ? 108 : 100 }
                PathLine { x: 61; y: 113 }
                // right (bass) side: the upper horn, then the waist
                PathCubic { x: art.headless ? 90 : 83; y: art.headless ? 87 : 84; control1X: art.headless ? 70 : 69; control1Y: art.headless ? 100 : 101; control2X: art.headless ? 80 : 74; control2Y: art.headless ? 84 : 88 }
                PathCubic { x: 88; y: art.headless ? 119 : 106; control1X: 97; control1Y: art.headless ? 91 : 80; control2X: art.headless ? 94 : 94; control2Y: art.headless ? 108 : 96 }
                PathCubic { x: 91; y: 160; control1X: 84; control1Y: 130; control2X: 94; control2Y: 140 }
                PathCubic { x: 50; y: 197; control1X: 90; control1Y: 182; control2X: 78; control2Y: 197 }
            }
        }
        // satin sheen
        Rectangle { x: 22; y: 128; width: 20; height: 50; radius: 10; rotation: -18; color: "white"; opacity: 0.06 }
        // two humbuckers and the bridge
        Repeater {
            model: [134, 160]
            Rectangle {
                x: 35; y: modelData; width: 30; height: 10; radius: 2
                color: "#141414"; border.width: 0.8; border.color: "#3a3a3a"
                Row { anchors.centerIn: parent; spacing: 1.6; Repeater { model: 7; Rectangle { width: 2; height: 2; radius: 1; color: "#6a6a6a" } } }
            }
        }
        Rectangle { x: art.headless ? 33 : 35; y: 179; width: art.headless ? 34 : 30; height: art.headless ? 7 : 8; radius: 1.5; color: art.hardware }
        Repeater {  // volume, tone, switch
            model: [{ x: 74, y: 170 }, { x: 78, y: 181 }, { x: 70, y: 150 }]
            Rectangle { x: modelData.x; y: modelData.y; width: index === 2 ? 3 : 6; height: index === 2 ? 8 : 6; radius: index === 2 ? 1 : 3; color: art.hardware }
        }
    }
    }
}
