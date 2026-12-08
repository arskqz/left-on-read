import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

// Finder's centre: one set builder. The set is search matches ∩ status ∩ tag
// filter (with no search text: every conversation with that status and tags).
// Results list one row per match (or per conversation), the preview below shows
// the selected conversation with the matches marked, and the tag column on the
// right feeds the tag filter. Actions act on the whole set. Replace (Ctrl+H)
// adds a replacement row: each match gets a checkbox and shows what it becomes.
Rectangle {
    id: root

    signal reviewRequested()  // a queue was made or a conversation opened: switch to Review

    readonly property var finder: backend.finder
    property bool replaceOpen: false

    function focusSearch() {
        searchField.forceActiveFocus()
        searchField.selectAll()
    }

    // Ctrl+H: show replace; the cursor goes to the search field until it has text.
    function focusReplace() {
        setReplaceOpen(true)
        const field = searchField.text === "" ? searchField : replaceField
        field.forceActiveFocus()
        field.selectAll()
    }

    function setReplaceOpen(open) {
        replaceOpen = open
        replaceDebounce.stop()
        finder.setReplace(open, replaceField.text)
    }

    function toggleCurrentChecked() {
        const item = results.currentItem
        if (finder.replaceActive && item && item.messageIndex >= 0)
            finder.setChecked(finder.currentRow, !item.included)
    }

    function runSearch() {
        const roles = []
        if (userBox.checked) roles.push("user")
        if (assistantBox.checked) roles.push("assistant")
        if (systemBox.checked) roles.push("system")
        finder.search(searchField.text, caseButton.checked, wordButton.checked, regexButton.checked,
                      roles, statusBox.currentValue ?? "all", tagField.text)
    }

    function openInReview(conversationId) {
        backend.openConversation(conversationId)
        root.reviewRequested()
    }

    function openCurrent() {
        if (results.currentItem)
            openInReview(results.currentItem.conversationId)
    }

    function focusResults() {
        if (results.count === 0)
            return
        if (finder.currentRow < 0)
            finder.select(0)
        results.forceActiveFocus()
    }

    function escapeHtml(s) {
        return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    }

    color: Theme.panel
    radius: Theme.radius

    Binding { target: root.finder; property: "active"; value: root.visible }

    Timer {
        id: debounce
        interval: 250
        onTriggered: root.runSearch()
    }
    Timer {
        id: replaceDebounce
        interval: 250
        onTriggered: root.finder.setReplace(root.replaceOpen, replaceField.text)
    }

    function syncColors() {
        finder.setColors(settings.highlightColor.toString(), Theme.onColor(settings.highlightColor).toString())
    }
    Component.onCompleted: { syncColors(); runSearch() }
    Connections {
        target: settings
        function onHighlightColorChanged() { root.syncColors() }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.gap
        spacing: 8

        // -- query ----------------------------------------------------------

        RowLayout {
            spacing: 6
            Layout.fillWidth: true

            Label { text: qsTr("Search"); color: Theme.textDim; Layout.preferredWidth: 52 }
            TextField {
                id: searchField
                objectName: "searchField"
                placeholderText: qsTr("Text to find (Ctrl+F)")
                Layout.fillWidth: true
                Layout.minimumWidth: 80
                onTextChanged: debounce.restart()
                onAccepted: root.focusResults()
                Keys.onDownPressed: root.focusResults()
            }
            ThemedButton {
                id: caseButton
                objectName: "caseButton"
                text: "Aa"
                checkable: true
                surface: Theme.panel
                tip: qsTr("Match case")
                onToggled: debounce.restart()
            }
            ThemedButton {
                id: wordButton
                objectName: "wordButton"
                text: "\\b"
                checkable: true
                surface: Theme.panel
                tip: qsTr("Whole word")
                onToggled: debounce.restart()
            }
            ThemedButton {
                id: regexButton
                objectName: "regexButton"
                text: ".*"
                checkable: true
                surface: Theme.panel
                tip: qsTr("Regular expression")
                onToggled: debounce.restart()
            }
            ThemedButton {
                objectName: "replaceToggle"
                text: "⇄"
                checkable: true
                checked: root.replaceOpen
                surface: Theme.panel
                tip: qsTr("Replace (Ctrl+H)")
                onClicked: root.setReplaceOpen(!root.replaceOpen)
            }
        }

        RowLayout {
            visible: root.replaceOpen
            spacing: 6
            Layout.fillWidth: true

            Label { text: qsTr("Replace"); color: Theme.textDim; Layout.preferredWidth: 52 }
            TextField {
                id: replaceField
                objectName: "replaceField"
                placeholderText: regexButton.checked ? qsTr("Replacement (\\1, \\g<name> for groups)")
                                                     : qsTr("Replacement (empty deletes the match)")
                Layout.fillWidth: true
                Layout.minimumWidth: 80
                onTextChanged: replaceDebounce.restart()
                onAccepted: root.focusResults()
                Keys.onDownPressed: root.focusResults()
                Keys.onEscapePressed: {
                    root.setReplaceOpen(false)
                    searchField.forceActiveFocus()
                }
            }
            ThemedButton {
                objectName: "checkAllButton"
                text: qsTr("All")
                surface: Theme.panel
                enabled: root.finder.replaceActive && root.finder.matchCount > 0
                tip: qsTr("Check every match")
                onClicked: root.finder.setAllChecked(true)
            }
            ThemedButton {
                objectName: "checkNoneButton"
                text: qsTr("None")
                surface: Theme.panel
                enabled: root.finder.replaceActive && root.finder.matchCount > 0
                tip: qsTr("Uncheck every shown match")
                onClicked: root.finder.setAllChecked(false)
            }
            ThemedButton {
                objectName: "replaceButton"
                text: qsTr("Replace %n…", "", root.finder.replaceCount)
                surface: Theme.panel
                enabled: root.finder.canReplace
                tip: qsTr("Replace every checked match (one Finder undo step)")
                onClicked: replaceDialog.open()
            }
        }

        RowLayout {
            spacing: 6
            Layout.fillWidth: true

            Label { text: qsTr("In"); color: Theme.textDim; Layout.preferredWidth: 52 }
            CheckBox { id: userBox; text: qsTr("user"); checked: true; focusPolicy: Qt.NoFocus; onToggled: debounce.restart() }
            CheckBox { id: assistantBox; text: qsTr("assistant"); checked: true; focusPolicy: Qt.NoFocus; onToggled: debounce.restart() }
            CheckBox { id: systemBox; text: qsTr("system"); focusPolicy: Qt.NoFocus; onToggled: debounce.restart() }
            Item { Layout.fillWidth: true }
            ComboBox {
                id: statusBox
                objectName: "statusBox"
                focusPolicy: Qt.NoFocus
                textRole: "text"
                valueRole: "value"
                model: [
                    { value: "all", text: qsTr("All statuses") },
                    { value: "unreviewed", text: qsTr("Unreviewed") },
                    { value: "keep", text: qsTr("Kept") },
                    { value: "archive", text: qsTr("Archived") }
                ]
                Layout.preferredWidth: 150
                onActivated: debounce.restart()
            }
        }

        RowLayout {
            spacing: 6
            Layout.fillWidth: true

            Label { text: qsTr("Tags"); color: Theme.textDim; Layout.preferredWidth: 52 }
            TextField {
                id: tagField
                objectName: "tagFilterField"
                placeholderText: qsTr("Tag filter, e.g. night AND NOT fix-later")
                Layout.fillWidth: true
                Layout.minimumWidth: 80
                onTextChanged: debounce.restart()
                onAccepted: root.focusResults()
                Keys.onDownPressed: root.focusResults()
            }
        }

        // -- the set and its actions ------------------------------------------

        RowLayout {
            spacing: 6
            Layout.fillWidth: true

            Label {
                objectName: "setCount"
                text: root.finder.error !== "" ? root.finder.error
                    : root.finder.searchActive
                      ? qsTr("%1 match(es) in %2 conversation(s)").arg(root.finder.matchCount).arg(root.finder.conversationCount)
                        + (root.finder.truncated ? qsTr(" · showing the first %1").arg(root.finder.limit) : "")
                      : qsTr("%n conversation(s)", "", root.finder.conversationCount)
                        + (root.finder.truncated ? qsTr(" · showing the first %1").arg(root.finder.limit) : "")
                color: root.finder.error !== "" ? Theme.warning : Theme.textDim
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 40
                Layout.preferredWidth: 100
            }
            ThemedButton {
                objectName: "reviewSetButton"
                text: qsTr("Review these")
                surface: Theme.panel
                enabled: root.finder.conversationCount > 0 && root.finder.error === ""
                tip: qsTr("Make these conversations the review queue and switch to Review")
                onClicked: {
                    root.finder.reviewSet()
                    root.reviewRequested()
                }
            }
            ThemedButton {
                objectName: "tagSetButton"
                text: qsTr("Tag all…")
                surface: Theme.panel
                enabled: root.finder.conversationCount > 0 && root.finder.error === ""
                tip: qsTr("Add a tag to every conversation in the set (one Finder undo step)")
                onClicked: tagDialog.open()
            }
            // Bulk keep / archive only on a pure tag set: tag search results first.
            ThemedButton {
                objectName: "keepAllButton"
                visible: root.finder.canBulkStatus
                text: qsTr("Keep all…")
                surface: Theme.panel
                tip: qsTr("Mark every conversation in this tag set kept (one Finder undo step)")
                onClicked: statusDialog.ask("keep")
            }
            ThemedButton {
                objectName: "archiveAllButton"
                visible: root.finder.canBulkStatus
                text: qsTr("Archive all…")
                surface: Theme.panel
                tip: qsTr("Archive every conversation in this tag set (one Finder undo step)")
                onClicked: statusDialog.ask("archive")
            }
        }

        // -- results + preview | tags -----------------------------------------

        RowLayout {
            spacing: Theme.gap
            Layout.fillWidth: true
            Layout.fillHeight: true

            SplitView {
                orientation: Qt.Vertical
                Layout.fillWidth: true
                Layout.fillHeight: true

                ListView {
                    id: results
                    objectName: "resultList"
                    SplitView.fillHeight: true
                    SplitView.minimumHeight: 80
                    clip: true
                    spacing: 2
                    model: root.finder.results
                    currentIndex: root.finder.currentRow
                    keyNavigationEnabled: false
                    highlightMoveDuration: 0
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}

                    onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)

                    Keys.onUpPressed: {
                        if (root.finder.currentRow > 0)
                            root.finder.select(root.finder.currentRow - 1)
                        else
                            searchField.forceActiveFocus()
                    }
                    Keys.onDownPressed: root.finder.select(Math.min(root.finder.currentRow + 1, count - 1))
                    Keys.onReturnPressed: root.openCurrent()
                    Keys.onEnterPressed: root.openCurrent()
                    Keys.onEscapePressed: searchField.forceActiveFocus()

                    delegate: ItemDelegate {
                        id: resultRow
                        required property int index
                        required property int conversationId
                        required property int messageIndex
                        required property string role
                        required property string before
                        required property string hit
                        required property string after
                        required property string status
                        required property var tags
                        required property string replacement
                        required property bool included
                        readonly property bool current: ListView.isCurrentItem
                        readonly property bool replacing: root.finder.replaceActive && messageIndex >= 0

                        width: ListView.view.width - 10
                        padding: 6
                        hoverEnabled: true
                        focusPolicy: Qt.NoFocus
                        onClicked: {
                            root.finder.select(index)
                            results.forceActiveFocus()
                        }
                        onDoubleClicked: root.openInReview(conversationId)
                        // The current row holds the list's focus; as a button it would
                        // take Space as a click, so Space toggles the checkbox here.
                        Keys.onSpacePressed: root.toggleCurrentChecked()

                        background: Rectangle {
                            radius: Theme.smallRadius
                            color: resultRow.current ? Theme.fade(settings.highlightColor, 0.16)
                                 : resultRow.hovered ? Qt.rgba(1, 1, 1, 0.05) : "transparent"
                            border.width: resultRow.current ? 1 : 0
                            border.color: Theme.fade(settings.highlightColor, 0.7)
                        }
                        contentItem: RowLayout {
                            spacing: 8
                            CheckBox {
                                objectName: "replaceCheck"
                                visible: resultRow.replacing
                                checked: resultRow.included
                                focusPolicy: Qt.NoFocus
                                padding: 0
                                onToggled: root.finder.setChecked(resultRow.index, checked)
                                ToolTip.visible: hovered
                                ToolTip.delay: 500
                                ToolTip.text: qsTr("Replace this match (Space)")
                            }
                            Rectangle {
                                implicitWidth: 8
                                implicitHeight: 8
                                radius: 4
                                color: Theme.statusColor(resultRow.status)
                            }
                            Label {
                                text: "#" + resultRow.conversationId
                                color: Theme.textDim
                                Layout.preferredWidth: 44
                            }
                            // Tags as colour dots (fixed width so the columns line up);
                            // hover shows their names.
                            Item {
                                objectName: "resultTags"
                                implicitWidth: 46
                                implicitHeight: 10
                                Layout.preferredWidth: 46

                                Row {
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 3
                                    Repeater {
                                        model: resultRow.tags.slice(0, 4)
                                        delegate: Rectangle {
                                            required property string modelData
                                            width: 8
                                            height: 8
                                            radius: 4
                                            color: Theme.tagColor(modelData)
                                        }
                                    }
                                    Label {
                                        visible: resultRow.tags.length > 4
                                        text: "+" + (resultRow.tags.length - 4)
                                        color: Theme.textDim
                                        font.pixelSize: 10
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                                HoverHandler { id: tagHover }
                                ToolTip.visible: tagHover.hovered && resultRow.tags.length > 0
                                ToolTip.delay: 300
                                ToolTip.text: resultRow.tags.join(", ")
                            }
                            Label {
                                visible: resultRow.role !== ""
                                text: resultRow.role
                                color: Theme.textDim
                                font.pixelSize: 11
                                Layout.preferredWidth: 62
                            }
                            Label {
                                textFormat: Text.StyledText
                                text: resultRow.messageIndex < 0
                                    ? root.escapeHtml(resultRow.before || qsTr("(no user message)"))
                                    : root.escapeHtml(resultRow.before)
                                      + "<b><font color=\"" + settings.highlightColor + "\">"
                                      + (resultRow.replacing && resultRow.included
                                         ? "<s>" + root.escapeHtml(resultRow.hit) + "</s> → "
                                           + root.escapeHtml(resultRow.replacement)
                                         : root.escapeHtml(resultRow.hit))
                                      + "</font></b>"
                                      + root.escapeHtml(resultRow.after)
                                color: resultRow.status === "archive" ? Theme.textDim : Theme.text
                                elide: Text.ElideRight
                                maximumLineCount: 1
                                Layout.fillWidth: true
                                Layout.preferredWidth: 100
                            }
                        }
                    }

                    Label {
                        anchors.centerIn: parent
                        width: parent.width - 40
                        visible: results.count === 0
                        text: root.finder.error !== "" ? qsTr("Fix the search or tag filter above.")
                            : qsTr("Nothing matches.")
                        color: Theme.textDim
                        wrapMode: Text.Wrap
                        horizontalAlignment: Text.AlignHCenter
                    }
                }

                // Read-only view of the selected result's conversation.
                Rectangle {
                    SplitView.preferredHeight: root.height * 0.42
                    SplitView.minimumHeight: 80
                    color: Theme.pane
                    radius: Theme.smallRadius

                    ListView {
                        id: previewList
                        objectName: "previewList"
                        anchors.fill: parent
                        anchors.margins: 10
                        clip: true
                        spacing: 8
                        model: root.finder.preview
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}

                        delegate: Rectangle {
                            id: bubble
                            required property string role
                            required property string html
                            required property bool hasMatch
                            width: ListView.view.width - 12
                            implicitHeight: bubbleColumn.implicitHeight + 16
                            radius: Theme.smallRadius
                            color: role === "user" ? Qt.rgba(1, 1, 1, 0.06)
                                 : role === "assistant" ? Theme.fade(settings.highlightColor, 0.07)
                                 : "transparent"
                            border.width: hasMatch ? 1 : 0
                            border.color: Theme.fade(settings.highlightColor, 0.5)

                            ColumnLayout {
                                id: bubbleColumn
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 2
                                Label {
                                    text: bubble.role
                                    color: Theme.textDim
                                    font.pixelSize: 11
                                }
                                Text {
                                    text: bubble.html
                                    textFormat: Text.RichText
                                    wrapMode: Text.Wrap
                                    color: bubble.role === "system" ? Theme.textDim : Theme.text
                                    Layout.fillWidth: true
                                }
                            }
                        }

                        Label {
                            anchors.centerIn: parent
                            visible: previewList.count === 0
                            text: qsTr("Select a result to preview it. Enter or double-click opens it in Review.")
                            color: Theme.textDim
                            width: parent.width - 40
                            wrapMode: Text.Wrap
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }

                    Connections {
                        target: root.finder
                        function onPreviewChanged() {
                            Qt.callLater(() => {
                                if (root.finder.previewFocus >= 0 && root.finder.previewFocus < previewList.count)
                                    previewList.positionViewAtIndex(root.finder.previewFocus, ListView.Beginning)
                            })
                        }
                    }
                }
            }

            TagList {
                Layout.preferredWidth: 200
                Layout.maximumWidth: 200
                Layout.fillWidth: false  // a nested layout would otherwise inherit fill from its list
                Layout.fillHeight: true
                onTagClicked: (name) => {
                    tagField.text = backend.quoteTag(name)
                    debounce.stop()
                    root.runSearch()
                }
            }
        }
    }

    // -- dialogs ----------------------------------------------------------------

    Dialog {
        id: tagDialog
        objectName: "tagSetDialog"
        // Existing tags that contain what's typed.
        readonly property var suggestions: {
            const typed = tagName.text.trim().toLowerCase()
            return backend.allTags.map(t => t.name)
                .filter(n => typed === "" || n.toLowerCase().includes(typed)).slice(0, 8)
        }
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        title: qsTr("Tag all")
        standardButtons: Dialog.Ok | Dialog.Cancel
        onOpened: {
            tagName.text = ""
            tagName.forceActiveFocus()
            // OK stays off until there is a name to add.
            standardButton(Dialog.Ok).enabled = Qt.binding(() => tagName.text.trim() !== "")
        }
        onAccepted: if (tagName.text.trim() !== "") root.finder.tagSet(tagName.text)

        ColumnLayout {
            spacing: 8
            Label {
                text: qsTr("Add a tag to %n conversation(s). Undo in Finder with Ctrl+Z.", "", root.finder.conversationCount)
                wrapMode: Text.Wrap
                Layout.preferredWidth: 320
            }
            TextField {
                id: tagName
                objectName: "tagSetName"
                placeholderText: qsTr("Tag name")
                Layout.preferredWidth: 320
                onAccepted: if (text.trim() !== "") tagDialog.accept()
            }
            Flow {
                spacing: 6
                Layout.preferredWidth: 320
                Repeater {
                    model: tagDialog.suggestions
                    delegate: Rectangle {
                        id: suggestion
                        required property string modelData
                        radius: height / 2
                        color: Theme.tagColor(modelData)
                        implicitHeight: suggestionLabel.implicitHeight + 6
                        implicitWidth: suggestionLabel.implicitWidth + 16
                        Label {
                            id: suggestionLabel
                            anchors.centerIn: parent
                            text: suggestion.modelData
                            color: "#10131C"
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: tagName.text = suggestion.modelData
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: replaceDialog
        objectName: "replaceDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        title: qsTr("Replace")
        standardButtons: Dialog.Ok | Dialog.Cancel
        onAccepted: {
            root.finder.applyReplace()
            // Leave the replacement field, so Ctrl+Z undoes the replace instead of
            // the field's own text undo.
            results.forceActiveFocus()
        }

        // A layout, not a bare fixed-width Label: the Dialog would resize the
        // Label and loop on implicitWidth.
        ColumnLayout {
            Label {
                text: qsTr("Replace %n match(es)", "", root.finder.replaceCount)
                      + " " + qsTr("in up to %n conversation(s)?", "", root.finder.conversationCount)
                      + (root.finder.truncated ? " " + qsTr("Matches past the first %1 are replaced too.").arg(root.finder.limit) : "")
                      + " " + qsTr("Undo in Finder with Ctrl+Z.")
                wrapMode: Text.Wrap
                Layout.preferredWidth: 320
            }
        }
    }

    Dialog {
        id: statusDialog
        objectName: "statusDialog"
        property string status: "keep"
        property string expr: ""
        property int count: 0

        function ask(newStatus) {
            status = newStatus
            expr = tagField.text.trim()
            count = root.finder.conversationCount
            reasonBox.currentIndex = 0
            open()
        }

        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        title: status === "archive" ? qsTr("Archive all") : qsTr("Keep all")
        standardButtons: Dialog.Ok | Dialog.Cancel
        onAccepted: root.finder.setSetStatus(status,
            status === "archive" && reasonBox.currentIndex > 0 ? reasonBox.currentText : "")

        ColumnLayout {
            spacing: 8
            Label {
                text: (statusDialog.status === "archive"
                       ? qsTr("Archive %n conversation(s) tagged “%1”?", "", statusDialog.count)
                       : qsTr("Keep %n conversation(s) tagged “%1”?", "", statusDialog.count))
                      .arg(statusDialog.expr) + " " + qsTr("Undo in Finder with Ctrl+Z.")
                wrapMode: Text.Wrap
                Layout.preferredWidth: 320
            }
            RowLayout {
                visible: statusDialog.status === "archive"
                spacing: 8
                Label { text: qsTr("Reason") }
                ComboBox {
                    id: reasonBox
                    model: [qsTr("(none)")].concat(backend.archiveReasons)
                    Layout.fillWidth: true
                }
            }
        }
    }
}
