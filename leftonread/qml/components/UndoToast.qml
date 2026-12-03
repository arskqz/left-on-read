import QtQuick
import QtQuick.Controls
import ".."

// Brief note after an undo that changed something easy to miss (a turn restored
// or removed, a new conversation removed), or when Ctrl+Z stopped at the edit /
// review boundary. Not interactive.
Rectangle {
    id: root

    function show(text) {
        label.text = text
        visible = true
        timer.restart()
    }
    function dismiss() {
        visible = false
    }

    visible: false
    radius: Theme.radius
    color: Theme.panel
    border.color: Theme.fade(settings.highlightColor, 0.5)
    implicitWidth: label.implicitWidth + 28
    implicitHeight: label.implicitHeight + 16

    Timer {
        id: timer
        interval: 4000
        onTriggered: root.dismiss()
    }

    Label {
        id: label
        anchors.centerIn: parent
        color: Theme.text
    }
}
