import QtQuick
import QtQuick.Window
import "layer"

Window {
    width: 720; height: 460; visible: true; color: "#3b4b3a"
    // Stand-in for the map and QGC's tool strip.
    Rectangle { x: 10; y: 10; width: 64; height: 320; radius: 6; color: "#222222"; opacity: 0.85 }
    FlyViewCustomLayer {
        anchors.fill: parent
        occluders: QtObject { property rect toolStrip: Qt.rect(10, 10, 64, 320) }
        _sampleMsecs: 60
    }
}
