import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

// Dataset view: conversation list | conversation text + actions | counter + stats.
RowLayout {
    id: root

    property bool sidebarOpen: true
    property bool editing: false
    signal toggleSidebar()

    readonly property bool hasConversation: backend.currentRow >= 0
    // Focus is in a message text field (editable or not).
    readonly property bool inEditor: {
        const item = Window.activeFocusItem
        return item !== null && item.cursorPosition !== undefined
    }
    readonly property bool typing: inEditor && !Window.activeFocusItem.readOnly
    // Review keys (keep / archive / skip / move between conversations) are off while editing.
    readonly property bool reviewKeys: visible && !typing && !editing && hasConversation
    // In edit mode, arrows and Tab move between turns; these catch them when no turn has focus yet.
    readonly property bool turnKeys: visible && editing && !inEditor

    // Move focus out of any editor so its pending text is saved first.
    function commit() {
        focusSink.forceActiveFocus()
    }
    function keep() { commit(); backend.keep() }
    function archive() { commit(); backend.archive() }
    function skip() { commit(); backend.skip() }
    // Blank conversation (one empty user turn), opened for editing.
    function newConversation() {
        commit()
        backend.newConversation()
        setEditing(true)
    }
    function move(step) { commit(); backend.setCurrentRow(backend.currentRow + step) }
    function setEditing(on) {
        commit()
        editing = on && hasConversation
        if (editing)
            Qt.callLater(() => messageView.focusTurn(0, 1, false))
    }
    function deleteTurn(index) {
        commit()
        backend.deleteMessage(index)
        Qt.callLater(() => {
            if (messageView.count > 0)
                messageView.focusTurn(Math.min(index, messageView.count - 1), -1, false)
        })
    }

    // Edit-mode undo: saves the open field, then reverts the last edit of this
    // conversation (an unsaved change in the field is therefore what goes first).
    function undoEdit() {
        const turn = messageView.currentTurn
        commit()
        backend.undoEdit()
        Qt.callLater(() => {
            const i = Math.max(0, Math.min(turn, messageView.count - 1))
            if (messageView.count > 0 && !messageView.focusTurn(i, -1, true))
                messageView.focusTurn(i, 1, false)
        })
    }

    // Swap turn `index` with its neighbour; the cursor follows the moved turn.
    function moveTurn(index, step) {
        commit()
        backend.moveMessage(index, step)
        Qt.callLater(() => messageView.focusTurn(index + step, step, false))
    }
    function insertTurn(index, role) {
        commit()
        if (role === "system") {
            // A system turn always goes first, pre-filled with the project's prompt,
            // and is shown so it can be read and edited.
            backend.addSystemTurn()
            messageView.showSystem = true
            Qt.callLater(() => messageView.focusTurn(0, 1, false))
            return
        }
        backend.insertMessage(index, role)
        Qt.callLater(() => messageView.focusTurn(index, 1, false))
    }
    // Adds a turn after the focused one, or at the end when none has focus.
    function insertAfterCurrent() {
        const cur = messageView.currentTurn
        if (cur >= 0 && cur < messageView.count) {
            const item = messageView.itemAtIndex(cur)
            insertTurn(cur + 1, messageView.nextRole(item ? item.role : ""))
        } else {
            const last = messageView.itemAtIndex(messageView.count - 1)
            insertTurn(messageView.count, messageView.nextRole(last ? last.role : ""))
        }
    }

    objectName: "reviewScreen"
    spacing: Theme.gap

    Shortcut { sequences: ["K", "Right"]; enabled: root.reviewKeys; onActivated: root.keep() }
    Shortcut { sequences: ["A", "Left"]; enabled: root.reviewKeys; onActivated: root.archive() }
    Shortcut { sequence: "S"; enabled: root.reviewKeys; onActivated: root.skip() }
    Shortcut { sequence: "E"; enabled: root.reviewKeys; onActivated: root.setEditing(true) }
    Shortcut { sequence: "T"; enabled: root.reviewKeys; onActivated: tagPopup.open() }
    Shortcut { sequence: "Up"; enabled: root.reviewKeys; onActivated: root.move(-1) }
    Shortcut { sequence: "Down"; enabled: root.reviewKeys; onActivated: root.move(1) }
    // Also works when the queue is empty, so not tied to reviewKeys.
    Shortcut {
        sequence: "N"
        enabled: root.visible && !root.typing && !root.editing && backend.hasProject
        onActivated: root.newConversation()
    }

    Shortcut { sequence: "Ctrl+E"; enabled: root.visible && root.hasConversation; onActivated: root.setEditing(!root.editing) }
    Shortcut { sequences: ["Down", "Tab"]; enabled: root.turnKeys; onActivated: messageView.focusTurn(0, 1, false) }
    Shortcut { sequences: ["Up", "Shift+Tab"]; enabled: root.turnKeys; onActivated: messageView.focusTurn(messageView.count - 1, -1, true) }
    Shortcut {
        sequence: "Ctrl+D"
        enabled: root.visible && root.editing && root.inEditor && messageView.currentTurn >= 0
        onActivated: root.deleteTurn(messageView.currentTurn)
    }
    Shortcut {
        sequence: "Alt+Up"
        enabled: root.visible && root.editing && root.inEditor && messageView.currentTurn > 0
        onActivated: root.moveTurn(messageView.currentTurn, -1)
    }
    Shortcut {
        sequence: "Alt+Down"
        enabled: root.visible && root.editing && root.inEditor && messageView.currentTurn >= 0
                 && messageView.currentTurn < messageView.count - 1
        onActivated: root.moveTurn(messageView.currentTurn, 1)
    }
    Shortcut {
        sequences: ["Shift+Return", "Shift+Enter", "Ctrl+Return", "Ctrl+Enter"]
        enabled: root.visible && root.editing
        onActivated: root.insertAfterCurrent()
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

    ColumnLayout {
        spacing: 10
        Layout.fillWidth: true
        Layout.fillHeight: true

        Rectangle {
            color: Theme.pane
            radius: Theme.radius
            border.width: root.editing ? 1 : 0
            border.color: Theme.fade(settings.highlightColor, 0.5)
            Layout.fillWidth: true
            Layout.fillHeight: true

            Item { id: focusSink }  // takes focus so an open editor saves

            MessageView {
                id: messageView
                objectName: "messageView"
                anchors.fill: parent
                anchors.margins: 16
                editing: root.editing
                onDeleteRequested: (index) => root.deleteTurn(index)
                onInsertRequested: (index, role) => root.insertTurn(index, role)
                onMoveRequested: (index, step) => root.moveTurn(index, step)
                onUndoRequested: root.undoEdit()
            }

            Label {
                anchors.centerIn: parent
                visible: !root.hasConversation
                text: backend.totalCount > 0 ? qsTr("No conversations in this queue.")
                                             : qsTr("This project has no conversations.")
                color: Theme.textDim
            }

            ArchiveReasonToast {
                id: reasonToast
                objectName: "reasonToast"
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 14
                keysEnabled: root.visible && !root.typing
            }
            UndoToast {
                id: undoToast
                objectName: "undoToast"
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top
                anchors.topMargin: 14
            }
            TagPopup {
                id: tagPopup
                x: (parent.width - width) / 2
                y: Math.max(20, (parent.height - height) / 3)
            }
            Connections {
                target: backend
                enabled: root.visible
                function onArchived(id) { reasonToast.show(id) }
                function onUndoNote(text) { undoToast.show(text) }
                function onProjectChanged() {
                    reasonToast.dismiss()
                    undoToast.dismiss()
                }
            }
        }

        ActionBar {
            editing: root.editing
            hasConversation: root.hasConversation
            hasProject: backend.hasProject
            Layout.alignment: Qt.AlignHCenter
            onNewRequested: root.newConversation()
            onEditToggled: root.setEditing(!root.editing)
            onKeepRequested: root.keep()
            onArchiveRequested: root.archive()
            onSkipRequested: root.skip()
            onTagRequested: { root.commit(); tagPopup.open() }
        }
    }

    ColumnLayout {
        spacing: 10
        Layout.preferredWidth: 220
        Layout.maximumWidth: 260
        Layout.fillHeight: true

        Label {
            text: backend.reviewedCount + " / " + backend.totalCount
            color: settings.highlightColor
            font.pixelSize: 22
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 6
        }
        Label {
            text: qsTr("reviewed")
            color: Theme.textDimOn(settings.effectiveBackground)
            font.pixelSize: 11
            Layout.alignment: Qt.AlignHCenter
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.leftMargin: 20
            Layout.rightMargin: 20
            implicitHeight: 4
            radius: 2
            color: Theme.fade(Theme.textOn(settings.effectiveBackground), 0.12)
            Rectangle {
                height: parent.height
                radius: 2
                width: backend.totalCount > 0 ? parent.width * backend.reviewedCount / backend.totalCount : 0
                color: settings.highlightColor
            }
        }

        StatsPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: 30
            Layout.bottomMargin: 46
        }
    }
}
