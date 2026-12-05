import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

// Finder's tag column: every tag with its count. Click a tag to put it in the
// tag filter (`tagClicked`). Right-click to rename (or merge into another tag) or
// delete it everywhere; both are one Finder undo step.
ColumnLayout {
    id: root

    signal tagClicked(string name)

    spacing: 8

    Label {
        text: qsTr("Tags")
        color: Theme.text
        font.pixelSize: 15
    }

    ListView {
        id: list
        objectName: "tagList"
        clip: true
        spacing: 2
        model: backend.allTags
        Layout.fillWidth: true
        Layout.fillHeight: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}

        delegate: ItemDelegate {
            id: tagRow
            required property var modelData
            width: ListView.view.width - 8
            padding: 6
            hoverEnabled: true

            background: Rectangle {
                radius: Theme.smallRadius
                color: tagRow.hovered ? Qt.rgba(1, 1, 1, 0.05) : "transparent"
            }
            contentItem: RowLayout {
                spacing: 8
                Rectangle {
                    implicitWidth: 10
                    implicitHeight: 10
                    radius: 5
                    color: Theme.tagColor(tagRow.modelData.name)
                }
                Label {
                    text: tagRow.modelData.name
                    color: Theme.text
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                Label {
                    text: tagRow.modelData.count
                    color: Theme.textDim
                }
            }

            ToolTip.visible: hovered
            ToolTip.delay: 700
            ToolTip.text: qsTr("Click to filter · right-click to rename or delete")

            TapHandler {
                acceptedButtons: Qt.LeftButton
                onTapped: root.tagClicked(tagRow.modelData.name)
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                onTapped: {
                    tagMenu.tag = tagRow.modelData.name
                    tagMenu.tagCount = tagRow.modelData.count
                    tagMenu.popup()
                }
            }
        }

        Label {
            anchors.centerIn: parent
            width: parent.width - 20
            visible: list.count === 0
            text: qsTr("No tags yet. Press T in Review, or Tag all… here.")
            color: Theme.textDim
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
        }
    }

    Menu {
        id: tagMenu
        property string tag: ""
        property int tagCount: 0
        MenuItem {
            text: qsTr("Rename or merge…")
            onTriggered: {
                renameDialog.tag = tagMenu.tag
                renameDialog.open()
            }
        }
        MenuItem {
            text: qsTr("Delete…")
            onTriggered: {
                deleteDialog.tag = tagMenu.tag
                deleteDialog.count = tagMenu.tagCount
                deleteDialog.open()
            }
        }
    }

    Dialog {
        id: renameDialog
        property string tag: ""
        // Another existing tag with this name (case-insensitive): renaming merges into it.
        readonly property var target: {
            const name = nameField.text.trim().toLowerCase()
            return backend.allTags.find(t => t.name.toLowerCase() === name && t.name !== tag) ?? null
        }
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        title: qsTr("Rename tag")
        standardButtons: Dialog.Ok | Dialog.Cancel
        onOpened: {
            nameField.text = tag
            nameField.selectAll()
            nameField.forceActiveFocus()
        }
        onAccepted: if (nameField.text.trim() !== "") backend.renameTag(tag, nameField.text)

        ColumnLayout {
            spacing: 8
            TextField {
                id: nameField
                Layout.preferredWidth: 320
                onAccepted: renameDialog.accept()
            }
            Label {
                text: renameDialog.target
                    ? qsTr("Merges into the existing tag “%1” (%2).").arg(renameDialog.target.name).arg(renameDialog.target.count)
                    : qsTr("Renames it on every conversation. Undo in Finder with Ctrl+Z.")
                color: renameDialog.target ? Theme.warning : Theme.textDim
                wrapMode: Text.Wrap
                Layout.preferredWidth: 320
            }
        }
    }

    Dialog {
        id: deleteDialog
        property string tag: ""
        property int count: 0
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        title: qsTr("Delete tag")
        standardButtons: Dialog.Ok | Dialog.Cancel
        onAccepted: backend.deleteTag(tag)

        Label {
            text: qsTr("Remove “%1” from %2 conversation(s)? Undo in Finder with Ctrl+Z.").arg(deleteDialog.tag).arg(deleteDialog.count)
            wrapMode: Text.Wrap
            width: 320
        }
    }
}
