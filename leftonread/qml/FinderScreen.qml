import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

// Finder: find a set of conversations and act on it.
// Conversation list (same as Review) | set builder: search + tags (FinderPanel) |
// information: dataset counts and index status.
RowLayout {
    id: root

    property bool sidebarOpen: true
    signal toggleSidebar()
    signal reviewRequested()  // a queue was made or a result opened: switch to Review

    function focusSearch() {
        panel.focusSearch()
    }
    function focusReplace() {
        panel.focusReplace()
    }

    objectName: "finderScreen"
    spacing: Theme.gap

    component DataRow: RowLayout {
        property alias name: nameLabel.text
        property alias value: valueLabel.text
        Layout.fillWidth: true
        Label { id: nameLabel; color: Theme.textDim; Layout.fillWidth: true }
        Label { id: valueLabel; color: Theme.text; elide: Text.ElideMiddle; Layout.maximumWidth: 180 }
    }
    // For long values (schema, file name): the name on one line, the value wrapped below.
    component DataBlock: ColumnLayout {
        property alias name: blockName.text
        property alias value: blockValue.text
        spacing: 1
        Layout.fillWidth: true
        Label { id: blockName; color: Theme.textDim }
        Label {
            id: blockValue
            color: Theme.text
            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
            Layout.fillWidth: true
        }
    }

    Sidebar {
        title: qsTr("Conversations")
        open: root.sidebarOpen
        onToggleRequested: root.toggleSidebar()
        Layout.fillHeight: true
        Layout.preferredWidth: implicitWidth

        ColumnLayout {
            anchors.fill: parent
            spacing: 8

            QueueSelector {
                Layout.fillWidth: true
            }
            ConversationList {
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
        }
    }

    FinderPanel {
        id: panel
        Layout.fillWidth: true
        Layout.fillHeight: true
        onReviewRequested: root.reviewRequested()

        UndoToast {
            id: undoToast
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            anchors.topMargin: 14
        }
        Connections {
            target: backend
            enabled: root.visible
            function onUndoNote(text) { undoToast.show(text) }
            function onProjectChanged() { undoToast.dismiss() }
        }
        Connections {
            target: backend.finder
            function onNotice(text) { undoToast.show(text) }
        }
    }

    // Information only: dataset counts, index status (word stats in Phase 4).
    Rectangle {
        color: Theme.panel
        radius: Theme.radius
        Layout.preferredWidth: 240
        Layout.fillHeight: true

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.gap
            spacing: 6

            Label {
                text: qsTr("Dataset")
                color: Theme.text
                font.pixelSize: 16
                Layout.bottomMargin: 4
            }
            DataRow { name: qsTr("Conversations"); value: backend.counts.total }
            DataRow { name: qsTr("Kept"); value: backend.counts.keep }
            DataRow { name: qsTr("Archived"); value: backend.counts.archive }
            DataRow { name: qsTr("Unreviewed"); value: backend.counts.unreviewed }
            DataRow { name: qsTr("Tags"); value: backend.allTags.length }
            DataBlock { name: qsTr("Schema"); value: backend.schemaLabel; Layout.topMargin: 4 }
            DataBlock { name: qsTr("Source"); value: backend.sourceName; Layout.topMargin: 4 }

            Label {
                text: qsTr("Index")
                color: Theme.text
                font.pixelSize: 16
                Layout.topMargin: 14
                Layout.bottomMargin: 4
            }
            DataRow { name: qsTr("Search"); value: qsTr("ready · %n message(s)", "", backend.searchIndexSize) }

            Label {
                text: qsTr("Word stats arrive in a later update.")
                color: Theme.textDim
                wrapMode: Text.Wrap
                Layout.fillWidth: true
                Layout.topMargin: 14
            }
            Item { Layout.fillHeight: true }
        }
    }
}
