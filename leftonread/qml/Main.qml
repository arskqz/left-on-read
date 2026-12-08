import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ApplicationWindow {
    id: window
    width: 1240
    height: 780
    minimumWidth: 860
    minimumHeight: 540
    visible: true
    title: backend.hasProject ? backend.title + " - Left on Read" : "Left on Read"
    color: settings.backgroundColor

    property string mode: "review"  // review | finder | settings
    property bool sidebarOpen: true

    readonly property bool typing: {
        const item = activeFocusItem
        return item !== null && item.cursorPosition !== undefined && !item.readOnly
    }

    function setMode(newMode) {
        reviewScreen.setEditing(false)
        mode = newMode
    }

    // Saves an editor that still has focus before the window goes away.
    onClosing: contentItem.forceActiveFocus()

    palette {
        window: Theme.panel
        windowText: Theme.text
        base: Theme.pane
        alternateBase: Theme.panel
        text: Theme.text
        button: Theme.control
        buttonText: Theme.text
        brightText: "#FFFFFF"
        highlight: settings.highlightColor
        highlightedText: Theme.onColor(settings.highlightColor)
        placeholderText: Theme.textDim
        toolTipBase: Theme.control
        toolTipText: Theme.text
        light: "#4A4A52"
        midlight: "#3F3F46"
        mid: "#34343A"
        dark: "#1E1E22"
        shadow: "#000000"
        link: settings.highlightColor
    }

    background: Item {
        Image {
            anchors.fill: parent
            source: settings.backdrop
            visible: settings.backdrop !== ""
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
        }
        Rectangle {  // dims the backdrop so text stays readable (neutral, not the background colour)
            anchors.fill: parent
            visible: settings.backdrop !== ""
            color: settings.effectiveBackground
            opacity: 0.55
        }
    }

    menuBar: MenuBar {
        // A panel behind the titles keeps them readable on any background colour.
        background: Rectangle { implicitHeight: 30; color: Theme.panel }

        Menu {
            title: qsTr("&File")
            Action {
                text: qsTr("&New project from dataset...")
                shortcut: StandardKey.New
                onTriggered: sourceDialog.open()
            }
            Action {
                text: qsTr("&Open project...")
                shortcut: StandardKey.Open
                onTriggered: openDialog.open()
            }
            Action {
                text: qsTr("&Close project")
                enabled: backend.hasProject
                onTriggered: {
                    window.setMode("review")
                    backend.close()
                }
            }
            MenuSeparator {}
            Action {
                text: qsTr("&Export...")
                enabled: backend.hasProject
                onTriggered: exportOptions.ask()
            }
            MenuSeparator {}
            Action {
                text: qsTr("&Settings...")
                shortcut: "Ctrl+,"
                onTriggered: window.setMode("settings")
            }
            MenuSeparator {}
            Action {
                text: qsTr("&Quit")
                shortcut: StandardKey.Quit
                onTriggered: window.close()
            }
        }

        Menu {
            title: qsTr("&Edit")
            Action {
                text: qsTr("&Undo")
                shortcut: StandardKey.Undo
                enabled: backend.canUndo && !window.typing
                onTriggered: {
                    if (window.mode !== "review") {
                        backend.undoFinder()  // Finder and Settings: bulk changes only
                    } else if (reviewScreen.editing) {
                        reviewScreen.undoEdit()  // edit mode: only this conversation's edits
                    } else {
                        reviewScreen.commit()
                        backend.undoReview()  // review actions only; stops at an edit
                    }
                }
            }
            MenuSeparator {}
            Action {
                text: qsTr("&Find...")
                shortcut: StandardKey.Find
                enabled: backend.hasProject
                onTriggered: {
                    window.setMode("finder")
                    finderScreen.focusSearch()
                }
            }
            Action {
                text: qsTr("&Replace...")
                shortcut: "Ctrl+H"
                enabled: backend.hasProject
                onTriggered: {
                    window.setMode("finder")
                    finderScreen.focusReplace()
                }
            }
        }

        Menu {
            id: viewMenu
            title: qsTr("&View")
            Action {
                text: qsTr("&Review mode")
                checkable: true
                checked: window.mode === "review"
                enabled: backend.hasProject
                shortcut: "Ctrl+1"
                onTriggered: window.setMode("review")
            }
            Action {
                text: qsTr("&Finder mode")
                checkable: true
                checked: window.mode === "finder"
                enabled: backend.hasProject
                shortcut: "Ctrl+2"
                onTriggered: window.setMode("finder")
            }
            Action {
                text: qsTr("S&ettings")
                checkable: true
                checked: window.mode === "settings"
                shortcut: "Ctrl+3"
                onTriggered: window.setMode("settings")
            }
            MenuSeparator {}
            Action {
                text: qsTr("Show &sidebar")
                checkable: true
                checked: window.sidebarOpen
                shortcut: "Ctrl+B"
                onTriggered: window.sidebarOpen = !window.sidebarOpen
            }
        }
    }

    // -- dialogs -------------------------------------------------------------

    FileDialog {
        id: sourceDialog
        title: qsTr("Choose a dataset to import")
        nameFilters: [qsTr("Datasets (*.json *.jsonl)"), qsTr("All files (*)")]
        onAccepted: {
            projectDialog.selectedFile = backend.suggestProjectUrl(selectedFile)
            projectDialog.open()
        }
    }

    FileDialog {
        id: projectDialog
        title: qsTr("Save the new project as")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "dsproj"
        nameFilters: [qsTr("Projects (*.dsproj)")]
        onAccepted: backend.newProject(sourceDialog.selectedFile, selectedFile)
    }

    FileDialog {
        id: openDialog
        title: qsTr("Open a project")
        nameFilters: [qsTr("Projects (*.dsproj)"), qsTr("All files (*)")]
        onAccepted: backend.openProject(selectedFile)
    }

    FileDialog {
        id: exportDialog
        title: qsTr("Export to")
        fileMode: FileDialog.SaveFile
        nameFilters: [qsTr("Datasets (*.json *.jsonl)"), qsTr("All files (*)")]
        onAccepted: {
            reviewScreen.commit()
            backend.exportTo(selectedFile, exportOptions.which, exportOptions.expr)
        }
    }

    // What to export: a status and an optional tag filter, then the file.
    Dialog {
        id: exportOptions
        objectName: "exportOptions"
        property string which: "keep"
        readonly property string expr: exportTags.text.trim()
        readonly property string filterError: expr === "" ? "" : backend.tagFilterError(expr)
        readonly property int count: {
            backend.counts  // re-count when the data changes
            return backend.hasProject && filterError === "" ? backend.exportCount(which, expr) : 0
        }

        function ask() {
            reviewScreen.commit()
            open()
            exportTags.forceActiveFocus()
        }

        title: qsTr("Export")
        modal: true
        anchors.centerIn: parent
        footer: DialogButtonBox {
            Button {
                text: qsTr("Choose file…")
                enabled: exportOptions.count > 0
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
            Button {
                text: qsTr("Cancel")
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
        onAccepted: exportDialog.open()

        GridLayout {
            columns: 2
            columnSpacing: 12
            rowSpacing: 8

            Label { text: qsTr("Status") }
            RowLayout {
                spacing: 4
                Repeater {
                    model: [["keep", qsTr("Kept")], ["archive", qsTr("Archived")], ["all", qsTr("All")]]
                    delegate: RadioButton {
                        required property var modelData
                        text: modelData[1]
                        checked: exportOptions.which === modelData[0]
                        focusPolicy: Qt.NoFocus
                        onClicked: exportOptions.which = modelData[0]
                    }
                }
            }
            Label { text: qsTr("Tags") }
            TextField {
                id: exportTags
                objectName: "exportTags"
                placeholderText: qsTr("Optional, e.g. night AND NOT fix-later")
                Layout.preferredWidth: 300
                onAccepted: if (exportOptions.count > 0) exportOptions.accept()
            }
            Item { implicitWidth: 1 }
            Label {
                objectName: "exportCount"
                text: exportOptions.filterError !== "" ? qsTr("Tag filter: %1").arg(exportOptions.filterError)
                    : qsTr("%n conversation(s)", "", exportOptions.count)
                color: exportOptions.filterError !== "" ? Theme.warning : Theme.textDim
                wrapMode: Text.Wrap
                Layout.preferredWidth: 300
            }
            Item { implicitWidth: 1 }
            Label {
                text: qsTr("Same schema and formatting as the source. Tags, status and reasons are never written.")
                color: Theme.textDim
                font.pixelSize: 11
                wrapMode: Text.Wrap
                Layout.preferredWidth: 300
            }
        }
    }

    Dialog {
        id: schemaDialog
        title: qsTr("Choose the dataset schema")
        modal: true
        anchors.centerIn: parent
        standardButtons: Dialog.Ok | Dialog.Cancel
        property alias choices: schemaBox.model

        ColumnLayout {
            Label { text: qsTr("The schema could not be detected automatically.") }
            ComboBox {
                id: schemaBox
                Layout.fillWidth: true
                Layout.preferredWidth: 360
            }
        }
        onAccepted: backend.importWithSchema(schemaBox.currentIndex)
    }

    Dialog {
        id: messageDialog
        title: "Left on Read"
        modal: true
        anchors.centerIn: parent
        standardButtons: Dialog.Ok
        property alias text: messageLabel.text

        Label {
            id: messageLabel
            width: Math.min(480, window.width - 80)
            wrapMode: Text.Wrap
        }
    }

    Connections {
        target: backend
        function onMessage(text) {
            messageDialog.text = text
            messageDialog.open()
        }
        function onSchemaChoiceNeeded(labels) {
            schemaDialog.choices = labels
            schemaDialog.open()
        }
        function onProjectChanged() {
            reviewScreen.editing = false
        }
    }

    // -- content -------------------------------------------------------------

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.gap
        anchors.topMargin: 4
        spacing: 8

        // Mode switch
        Rectangle {
            visible: backend.hasProject
            color: Theme.panel
            radius: height / 2
            implicitHeight: 32
            implicitWidth: modeRow.implicitWidth + 8
            Layout.alignment: Qt.AlignHCenter

            Row {
                id: modeRow
                anchors.centerIn: parent
                spacing: 4

                Repeater {
                    model: [["review", qsTr("Review")], ["finder", qsTr("Finder")], ["settings", qsTr("Settings")]]
                    delegate: Rectangle {
                        id: tab
                        required property var modelData
                        readonly property bool active: window.mode === modelData[0]
                        width: 96
                        height: 26
                        radius: height / 2
                        color: active ? settings.highlightColor
                             : tabArea.containsMouse ? Theme.fade(settings.highlightColor, 0.12)
                             : "transparent"

                        Label {
                            anchors.centerIn: parent
                            text: tab.modelData[1]
                            color: tab.active ? Theme.onColor(settings.highlightColor) : Theme.text
                        }
                        MouseArea {
                            id: tabArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: window.setMode(tab.modelData[0])
                        }
                    }
                }
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: window.mode === "settings" ? 3 : !backend.hasProject ? 0 : window.mode === "review" ? 1 : 2

            StartScreen {
                sidebarOpen: window.sidebarOpen
                onToggleSidebar: window.sidebarOpen = !window.sidebarOpen
                onNewRequested: sourceDialog.open()
                onOpenRequested: openDialog.open()
            }
            ReviewScreen {
                id: reviewScreen
                sidebarOpen: window.sidebarOpen
                onToggleSidebar: window.sidebarOpen = !window.sidebarOpen
            }
            FinderScreen {
                id: finderScreen
                sidebarOpen: window.sidebarOpen
                onToggleSidebar: window.sidebarOpen = !window.sidebarOpen
                onReviewRequested: window.setMode("review")
            }
            SettingsScreen {
                id: settingsScreen
                onCloseRequested: window.setMode("review")
            }
        }
    }
}
