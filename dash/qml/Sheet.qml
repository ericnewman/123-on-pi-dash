import QtQuick

// A panel over the whole screen, for reading: a title, scrolling content and Close.
Rectangle {
    id: sheet
    property real u: 1
    property string title
    property string subtitle
    property alias actions: actionRow.data
    default property alias content: body.data
    anchors.fill: parent
    visible: false
    color: "#cc000000"
    MouseArea { anchors.fill: parent }      // swallow taps behind the panel

    Rectangle {
        anchors { fill: parent; margins: 16 * sheet.u }
        radius: 14 * sheet.u
        color: "#f5161513"; border.color: "#3b3a36"

        Column {
            id: head
            x: 22 * sheet.u; y: 16 * sheet.u; width: parent.width - 180 * sheet.u
            Text { text: sheet.title; color: "#efe6d2"; width: parent.width; elide: Text.ElideRight
                   font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 26 * sheet.u } }
            Text { text: sheet.subtitle; visible: text !== ""; color: "#8d8676"; width: parent.width; wrapMode: Text.WordWrap
                   font { family: "Barlow Semi Condensed"; pixelSize: 14 * sheet.u } }
        }
        Row {
            id: actionRow
            anchors { right: parent.right; rightMargin: 16 * sheet.u; top: parent.top; topMargin: 14 * sheet.u }
            spacing: 10 * sheet.u
            Button { u: sheet.u; text: "CLOSE"; onClicked: sheet.visible = false }
        }
        Flickable {
            id: flick
            anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: parent.bottom
                      leftMargin: 22 * sheet.u; rightMargin: 22 * sheet.u; topMargin: 14 * sheet.u; bottomMargin: 14 * sheet.u }
            clip: true
            contentHeight: body.childrenRect.height
            boundsBehavior: Flickable.StopAtBounds
            Item { id: body; width: flick.width; height: childrenRect.height }
        }
    }
}
