import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "components"

// Settings (Ctrl+, / Ctrl+3): configuration, one section at a time.
// Project = the project system prompt (plan §8.1). App = appearance.
RowLayout {
    id: root

    signal closeRequested()  // "Back" when no project is open

    readonly property var ps: backend.projectSettings
    property string section: backend.hasProject ? "project" : "app"

    objectName: "settingsScreen"
    spacing: Theme.gap

    Connections {
        target: backend
        function onProjectChanged() { root.section = backend.hasProject ? "project" : "app" }
    }

    // -- section list ------------------------------------------------------------

    Rectangle {
        color: Theme.panel
        radius: Theme.radius
        Layout.preferredWidth: 200
        Layout.fillHeight: true

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.gap
            spacing: 4

            Label {
                text: qsTr("Settings")
                color: Theme.text
                font.pixelSize: 16
                Layout.bottomMargin: 8
            }
            Repeater {
                model: [["project", qsTr("Project")], ["app", qsTr("App")]]
                delegate: ItemDelegate {
                    id: sectionItem
                    required property var modelData
                    readonly property bool current: root.section === modelData[0]
                    objectName: "section_" + modelData[0]
                    text: modelData[1]
                    enabled: modelData[0] !== "project" || backend.hasProject
                    focusPolicy: Qt.NoFocus
                    Layout.fillWidth: true
                    onClicked: root.section = modelData[0]
                    background: Rectangle {
                        radius: Theme.smallRadius
                        color: sectionItem.current ? Theme.fade(settings.highlightColor, 0.16)
                             : sectionItem.hovered ? Qt.rgba(1, 1, 1, 0.05) : "transparent"
                    }
                }
            }
            Label {
                visible: !backend.hasProject
                text: qsTr("Open a project to change its settings.")
                color: Theme.textDim
                wrapMode: Text.Wrap
                font.pixelSize: 11
                Layout.fillWidth: true
                Layout.topMargin: 6
            }
            Item { Layout.fillHeight: true }
            ThemedButton {
                visible: !backend.hasProject
                text: qsTr("Back")
                surface: Theme.panel
                onClicked: root.closeRequested()
            }
        }
    }

    // -- section content ---------------------------------------------------------

    Rectangle {
        color: Theme.panel
        radius: Theme.radius
        Layout.fillWidth: true
        Layout.fillHeight: true

        UndoToast {
            id: toast
            z: 1
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            anchors.topMargin: 14
        }
        Connections {
            target: root.ps
            function onNotice(text) { toast.show(text) }
        }
        Connections {
            target: backend
            enabled: root.visible
            function onUndoNote(text) { toast.show(text) }
        }

        StackLayout {
            anchors.fill: parent
            anchors.margins: Theme.gap * 1.5
            currentIndex: root.section === "project" ? 0 : 1

            // Project: the system prompt.
            ColumnLayout {
                spacing: 10

                Label {
                    text: qsTr("System prompt")
                    color: Theme.text
                    font.pixelSize: 16
                }
                Label {
                    text: qsTr("While this is on, new conversations (N) start with this prompt. "
                               + "Apply to all writes it as the first turn of every conversation: "
                               + "it replaces an existing leading system turn or adds one. "
                               + "Turning it off changes nothing in your conversations.")
                    color: Theme.textDim
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                Switch {
                    id: promptSwitch
                    objectName: "promptSwitch"
                    text: qsTr("Use a project system prompt")
                    checked: root.ps.systemPromptEnabled
                    focusPolicy: Qt.NoFocus
                    onToggled: {
                        root.ps.save(promptEditor.text, checked)
                        // Clicking broke the binding; restore it so it follows a project change.
                        checked = Qt.binding(() => root.ps.systemPromptEnabled)
                    }
                }
                Label {
                    objectName: "prefillNote"
                    visible: root.ps.prefilled && promptEditor.text === root.ps.systemPrompt
                    text: qsTr("Pre-filled with the most common system prompt in this dataset. Nothing is applied until you confirm.")
                    color: Theme.warning
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 120

                    TextArea {
                        id: promptEditor
                        objectName: "promptEditor"
                        wrapMode: TextEdit.Wrap
                        selectByMouse: true
                        placeholderText: qsTr("You are …")
                        color: Theme.text
                        selectionColor: Theme.fade(settings.highlightColor, 0.45)
                        selectedTextColor: Theme.text
                        background: Rectangle {
                            radius: Theme.smallRadius
                            color: Qt.rgba(1, 1, 1, 0.05)
                            border.width: 1
                            border.color: promptEditor.activeFocus ? settings.highlightColor : Qt.rgba(1, 1, 1, 0.12)
                        }
                        Component.onCompleted: text = root.ps.systemPrompt
                        Connections {
                            target: root.ps
                            function onChanged() {
                                if (promptEditor.text !== root.ps.systemPrompt)
                                    promptEditor.text = root.ps.systemPrompt
                            }
                        }
                    }
                }
                RowLayout {
                    spacing: 8
                    Item { Layout.fillWidth: true }
                    ThemedButton {
                        objectName: "promptRevert"
                        text: qsTr("Revert")
                        surface: Theme.panel
                        enabled: promptEditor.text !== root.ps.systemPrompt
                        onClicked: promptEditor.text = root.ps.systemPrompt
                    }
                    ThemedButton {
                        objectName: "promptSave"
                        text: qsTr("Save")
                        surface: Theme.panel
                        enabled: promptEditor.text !== root.ps.systemPrompt || root.ps.prefilled
                        tip: qsTr("Store the prompt in the project without changing any conversation")
                        onClicked: root.ps.save(promptEditor.text, promptSwitch.checked)
                    }
                    ThemedButton {
                        objectName: "promptApply"
                        text: qsTr("Apply to all…")
                        surface: Theme.panel
                        enabled: promptSwitch.checked && promptEditor.text.trim() !== ""
                        tip: promptSwitch.checked ? qsTr("Make this the first turn of every conversation (one undo step)")
                                                  : qsTr("Switch the prompt on first")
                        onClicked: applyDialog.ask()
                    }
                }
            }

            // App: appearance.
            ColumnLayout {
                spacing: 12

                Label {
                    text: qsTr("Appearance")
                    color: Theme.text
                    font.pixelSize: 16
                }

                GridLayout {
                    columns: 3
                    columnSpacing: 12
                    rowSpacing: 10

                    Label { text: qsTr("Background colour"); color: Theme.textDim }
                    Rectangle {
                        implicitWidth: 28
                        implicitHeight: 20
                        radius: 4
                        color: settings.backgroundColor
                        border.color: Qt.rgba(1, 1, 1, 0.3)
                        opacity: settings.backdrop === "" ? 1 : 0.35
                    }
                    ThemedButton {
                        text: qsTr("Change…")
                        surface: Theme.panel
                        tip: qsTr("A solid colour. Picking one turns off the backdrop.")
                        onClicked: backgroundDialog.open()
                    }

                    Label { text: qsTr("Highlight colour"); color: Theme.textDim }
                    Rectangle {
                        implicitWidth: 28
                        implicitHeight: 20
                        radius: 4
                        color: settings.highlightColor
                        border.color: Qt.rgba(1, 1, 1, 0.3)
                    }
                    ThemedButton {
                        text: qsTr("Change…")
                        surface: Theme.panel
                        onClicked: highlightDialog.open()
                    }

                    Label { text: qsTr("Backdrop"); color: Theme.textDim }
                    ComboBox {
                        id: backdropBox
                        objectName: "backdropBox"
                        focusPolicy: Qt.NoFocus
                        model: [qsTr("None")].concat(settings.backdrops.map(
                            u => decodeURIComponent(u.substring(u.lastIndexOf("/") + 1))))
                        currentIndex: settings.backdrop === "" ? 0 : settings.backdrops.indexOf(settings.backdrop) + 1
                        Layout.preferredWidth: 220
                        onActivated: (index) => settings.setBackdrop(index === 0 ? "" : settings.backdrops[index - 1])
                    }
                    RowLayout {
                        spacing: 6
                        ThemedButton {
                            text: qsTr("Open folder")
                            surface: Theme.panel
                            tip: qsTr("Put .png / .jpg / .webp files here, then Reload")
                            onClicked: settings.openBackdropsFolder()
                        }
                        ThemedButton {
                            text: qsTr("Reload")
                            surface: Theme.panel
                            onClicked: settings.reloadBackdrops()
                        }
                    }
                }

                Label {
                    text: qsTr("The background is either a colour or a backdrop, never both.")
                    color: Theme.textDim
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                ThemedButton {
                    text: qsTr("Reset to defaults")
                    surface: Theme.panel
                    onClicked: settings.resetAppearance()
                }
                Item { Layout.fillHeight: true }
            }
        }
    }

    // -- dialogs -------------------------------------------------------------------

    ColorDialog {
        id: backgroundDialog
        title: qsTr("Background colour")
        selectedColor: settings.backgroundColor
        onAccepted: settings.setBackgroundColor(selectedColor)
    }

    ColorDialog {
        id: highlightDialog
        title: qsTr("Highlight colour")
        selectedColor: settings.highlightColor
        onAccepted: settings.setHighlightColor(selectedColor)
    }

    Dialog {
        id: applyDialog
        objectName: "applyPromptDialog"
        property int inserts: 0
        property int replaces: 0

        function ask() {
            const plan = root.ps.plan(promptEditor.text)
            inserts = plan.insert
            replaces = plan.replace
            open()
        }

        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        title: qsTr("Apply system prompt")
        standardButtons: inserts + replaces > 0 ? Dialog.Ok | Dialog.Cancel : Dialog.Ok
        onAccepted: {
            if (inserts + replaces > 0)
                root.ps.applyToAll(promptEditor.text)
            // Leave the editor, so Ctrl+Z undoes the apply instead of the editor's text undo.
            root.forceActiveFocus()
        }

        ColumnLayout {  // not a bare fixed-width Label: that loops on implicitWidth
            Label {
                Layout.preferredWidth: 340
                wrapMode: Text.Wrap
                text: applyDialog.inserts + applyDialog.replaces === 0
                      ? qsTr("Every conversation already starts with this prompt.")
                      : qsTr("Add it to %n conversation(s) without a system turn", "", applyDialog.inserts)
                        + qsTr(" and replace the leading system turn in %n other(s)?", "", applyDialog.replaces)
                        + " " + qsTr("One undo step: Ctrl+Z here or in Finder.")
            }
        }
    }
}
