import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

// Tags of the current conversation (T in Review). Type to add, with suggestions
// from existing tags; click a chip (or Backspace in the empty field) to remove.
Popup {
    id: root

    readonly property var current: backend.currentStats.tags || []
    // Existing tags not on this conversation that contain what's typed.
    readonly property var suggestions: {
        const typed = field.text.trim().toLowerCase()
        const have = current.map(t => t.toLowerCase())
        return backend.allTags.map(t => t.name)
            .filter(n => !have.includes(n.toLowerCase()) && n.toLowerCase().includes(typed))
            .slice(0, 8)
    }
    property int highlighted: -1  // suggestion picked with ↑ / ↓; -1 = the typed text

    function add(name) {
        if (name.trim() !== "")
            backend.addTag(name)
        field.text = ""
        highlighted = -1
    }

    objectName: "tagPopup"
    modal: true
    focus: true
    padding: 14
    width: 380
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onOpened: {
        field.text = ""
        highlighted = -1
        field.forceActiveFocus()
    }

    background: Rectangle {
        color: Theme.panel
        radius: Theme.radius
        border.color: Theme.fade(settings.highlightColor, 0.5)
    }

    contentItem: ColumnLayout {
        spacing: 10

        Label {
            text: qsTr("Tags · #%1").arg(backend.currentStats.id ?? "")
            color: Theme.text
            font.pixelSize: 15
        }

        Flow {
            spacing: 6
            Layout.fillWidth: true

            Label {
                visible: root.current.length === 0
                text: qsTr("No tags yet.")
                color: Theme.textDim
            }
            Repeater {
                model: root.current
                delegate: Rectangle {
                    id: chip
                    required property string modelData
                    radius: height / 2
                    color: chipArea.containsMouse ? Theme.fade(Theme.tagColor(modelData), 0.7) : Theme.tagColor(modelData)
                    implicitHeight: chipLabel.implicitHeight + 6
                    implicitWidth: chipLabel.implicitWidth + 16

                    Label {
                        id: chipLabel
                        anchors.centerIn: parent
                        text: chip.modelData + "  ×"
                        color: "#10131C"
                    }
                    MouseArea {
                        id: chipArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: backend.removeTag(chip.modelData)
                    }
                    ToolTip.visible: chipArea.containsMouse
                    ToolTip.delay: 500
                    ToolTip.text: qsTr("Remove this tag")
                }
            }
        }

        TextField {
            id: field
            objectName: "tagField"
            placeholderText: qsTr("Add a tag…")
            Layout.fillWidth: true
            onTextChanged: root.highlighted = -1
            onAccepted: root.add(root.highlighted >= 0 ? root.suggestions[root.highlighted] : text)

            Keys.onPressed: (event) => {
                if (event.key === Qt.Key_Backspace && text === "" && root.current.length > 0) {
                    backend.removeTag(root.current[root.current.length - 1])
                    event.accepted = true
                } else if (event.key === Qt.Key_Down && root.suggestions.length > 0) {
                    root.highlighted = Math.min(root.highlighted + 1, root.suggestions.length - 1)
                    event.accepted = true
                } else if (event.key === Qt.Key_Up && root.highlighted >= 0) {
                    root.highlighted -= 1
                    event.accepted = true
                } else if (event.key === Qt.Key_Tab && root.suggestions.length > 0) {
                    text = root.suggestions[Math.max(root.highlighted, 0)]
                    event.accepted = true
                }
            }
        }

        Repeater {
            model: root.suggestions
            delegate: Label {
                id: suggestion
                required property int index
                required property string modelData
                text: modelData
                color: index === root.highlighted || suggestionArea.containsMouse ? settings.highlightColor : Theme.textDim
                Layout.leftMargin: 8
                MouseArea {
                    id: suggestionArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.add(suggestion.modelData)
                }
            }
        }

        Label {
            text: qsTr("Enter add · Tab complete · ↑↓ pick · Backspace remove last · Esc close")
            color: Theme.textDim
            font.pixelSize: 11
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
    }
}
