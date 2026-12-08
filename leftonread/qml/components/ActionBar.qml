import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

// Edit | Keep | Archive | Skip | Tag | New | Controls
RowLayout {
    id: root

    property bool editing: false
    property bool hasConversation: false
    property bool hasProject: false

    signal editToggled()
    signal keepRequested()
    signal archiveRequested()
    signal skipRequested()
    signal newRequested()
    signal tagRequested()

    spacing: 8

    ThemedButton {
        text: root.editing ? qsTr("Done (Ctrl+E)") : qsTr("Edit (E)")
        checkable: true
        checked: root.editing
        enabled: root.hasConversation
        tip: qsTr("Edit the message text. Changes save when you leave a message.")
        onClicked: root.editToggled()
    }
    ThemedButton {
        text: qsTr("Keep (→)")
        accent: true
        enabled: root.hasConversation
        tip: qsTr("Mark as keep and go to the next unreviewed conversation")
        onClicked: root.keepRequested()
    }
    ThemedButton {
        text: qsTr("Archive (←)")
        enabled: root.hasConversation
        tip: qsTr("Move to the archive (not deleted) and go to the next unreviewed conversation")
        onClicked: root.archiveRequested()
    }
    ThemedButton {
        text: qsTr("Skip (S)")
        enabled: root.hasConversation
        tip: qsTr("Leave unreviewed and go to the next one")
        onClicked: root.skipRequested()
    }
    ThemedButton {
        text: qsTr("Tag (T)")
        enabled: root.hasConversation && !root.editing
        tip: qsTr("Add or remove tags on this conversation")
        onClicked: root.tagRequested()
    }
    ThemedButton {
        text: qsTr("New (N)")
        enabled: root.hasProject
        tip: qsTr("Start a blank conversation (one empty user turn). Undo with Ctrl+Z.")
        onClicked: root.newRequested()
    }
    ThemedButton {
        text: qsTr("Controls")
        tip: qsTr("Keyboard shortcuts")
        onClicked: keysPopup.opened ? keysPopup.close() : keysPopup.open()

        Popup {
            id: keysPopup
            y: -height - 8
            x: (parent.width - width) / 2
            padding: 14
            background: Rectangle {
                color: Theme.panel
                radius: Theme.radius
                border.color: Theme.fade(settings.highlightColor, 0.4)
            }

            ColumnLayout {
                spacing: 4

                Repeater {
                    model: [
                        ["→ / K", qsTr("Keep")],
                        ["← / A", qsTr("Archive")],
                        ["S", qsTr("Skip")],
                        ["↑ / ↓", qsTr("Previous / next conversation")],
                        ["N", qsTr("New conversation")],
                        ["T", qsTr("Tags of this conversation")],
                        ["E / Ctrl+E", qsTr("Start / stop editing")],
                        ["Tab / ↑ ↓", qsTr("Next / previous turn (editing)")],
                        ["Shift+Enter", qsTr("Add turn below (editing)")],
                        ["Alt+↑ / Alt+↓", qsTr("Move turn up / down (editing)")],
                        ["1 – 4", qsTr("Archive reason (right after archiving)")],
                        ["Ctrl+D", qsTr("Delete turn (editing)")],
                        ["Ctrl+Z", qsTr("Undo: review actions here, edits while editing, bulk changes in Finder")],
                        ["Ctrl+F", qsTr("Search in Finder")],
                        ["Ctrl+H", qsTr("Replace in Finder")],
                        ["Ctrl+1 / 2 / 3", qsTr("Review / Finder / Settings")],
                        ["Ctrl+,", qsTr("Settings")]
                    ]
                    delegate: RowLayout {
                        required property var modelData
                        spacing: 18
                        Label {
                            text: parent.modelData[0]
                            color: settings.highlightColor
                            Layout.preferredWidth: 90
                        }
                        Label {
                            text: parent.modelData[1]
                            color: Theme.text
                        }
                    }
                }
            }
        }
    }
}
