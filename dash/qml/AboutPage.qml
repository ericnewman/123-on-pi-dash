import QtQuick

// About: the app is the title, with its icon; Endogen signs it below (brand rule: the app is
// the hero, the Endogen lockup is attribution). Then the version, the manual, and the notices.
Item {
    id: page
    readonly property real u: win.u
    readonly property color cream: "#efe6d2"
    readonly property color muted: "#8d8676"
    readonly property color phosphor: "#33FF33"     // Endogen P31, for the one line that names Endogen

    component Head: Text {
        color: page.cream; topPadding: 10 * page.u
        font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 17 * page.u; letterSpacing: 0.5 * page.u }
    }
    component Body: Text {
        color: "#c9c1b0"; wrapMode: Text.WordWrap; width: parent ? parent.width : 0
        font { family: "Barlow Semi Condensed"; pixelSize: 14 * page.u }
    }

    Item {
        width: 800 * page.u; height: 480 * page.u
        anchors.centerIn: parent

        // the app
        Column {
            x: 24 * page.u; y: 28 * page.u; width: 280 * page.u
            spacing: 10 * page.u
            Image {
                source: about.brandUrl + "/app-icon.png"
                width: 112 * page.u; height: width
                sourceSize: Qt.size(width, height); smooth: true
            }
            Text {
                text: "123 On Pi"; color: page.cream
                font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 44 * page.u }
            }
            Text {
                width: parent.width; wrapMode: Text.WordWrap; color: page.muted
                text: "A vintage digital dash for the 123\\TUNE+ ignition, for classic cars."
                font { family: "Barlow Semi Condensed"; pixelSize: 16 * page.u }
            }
            Text {
                color: page.cream
                text: "Version " + about.version + (about.build ? "  (build " + about.build + ")" : "")
                font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 16 * page.u }
            }
            Button {
                u: page.u; text: "DEMO"
                onClicked: demo.start()
            }
            Item { width: 1; height: 2 * page.u }
            Row {
                spacing: 10 * page.u
                Text { text: "by"; color: page.muted; anchors.verticalCenter: parent.verticalCenter
                       font { family: "Barlow Semi Condensed"; pixelSize: 16 * page.u } }
                Image {
                    source: about.brandUrl + "/endogen-lockup-dark.png"
                    width: 160 * page.u; height: width * 221 / 540
                    sourceSize: Qt.size(width, height); smooth: true
                }
            }
            Text { text: "© 2026 Endogen LLC"; color: page.muted
                   font { family: "Barlow Semi Condensed"; pixelSize: 14 * page.u } }
        }

        // the notices, scrolling
        Rectangle {
            x: 320 * page.u; y: 58 * page.u; width: 466 * page.u; height: 410 * page.u
            radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"
            Flickable {
                id: notes
                anchors { fill: parent; margins: 16 * page.u }
                clip: true
                contentHeight: col.height
                boundsBehavior: Flickable.StopAtBounds
                Column {
                    id: col
                    width: notes.width
                    spacing: 4 * page.u

                    Head { text: "Manual and support"; topPadding: 0 }
                    Body { text: "On your phone or computer, visit:" }
                    Text {
                        text: about.manualUrl; color: "#33FF33"      // Endogen phosphor, for links on dark
                        font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 26 * page.u; letterSpacing: 0.5 * page.u }
                    }
                    Body { text: "The manual covers setup, the screens, calibration and the curve guide." }

                    Head { text: "Copyright and license" }
                    Body { text: "© 2026 Endogen LLC. 123 On Pi and its gauge artwork are licensed under the Apache License 2.0. "
                                 + "The Endogen name and logo aren't covered by the license; see NOTICE." }

                    Head { text: "123ignition" }
                    Body { text: "123\\TUNE+, 123\\SWITCH and 123ignition are trademarks of Albertronic B.V. "
                                 + "123 On Pi is an independent project, not an official product of Albertronic B.V., "
                                 + "and isn't made, endorsed or supported by them." }
                    Body { text: "The preset curves in ~/123 Curves are converted from the curve tables in 123ignition's "
                                 + "published 123\\SWITCH installation manuals, and remain theirs. They're for your own use." }

                    Head { text: "Protocol sources" }
                    Body { text: "How the dash reads the distributor comes from public reverse-engineering work by others. "
                                 + "Those projects publish their source without an open-source license, so the dash reuses "
                                 + "facts about the protocol, not their code: github.com/iafilius/123Tune-plus-Simulator "
                                 + "(BRSP link, start-up requests, frame format); github.com/niedi74/waveshare-vdo-clock and "
                                 + "its 123TUNE BLE protocol notes (the NUS link); github.com/niedi74/spartan3v2-can-adapter "
                                 + "(a cross-check of the NUS decoding)." }

                    Head { text: "Engine figures" }
                    Body { text: "Published advance figures come from the Lucas distributor specifications compiled by TDC "
                                 + "Engineering (mgaguru.com), the MGB distributor curves table at mgb-stuff.org.uk and the "
                                 + "Triumph TR6 PI workshop manual. MG, Triumph, Jaguar and the other "
                                 + "marques named are trademarks of their owners." }

                    Head { text: "Read-only" }
                    Body { text: "The dash only reads the distributor: it never changes its curve or settings. "
                                 + "Its checks and advice are a guide; confirm timing with a timing light." }

                    Head { text: "Open source" }
                    Body { text: "Built with Qt 6 and Qt for Python (PySide6), under the GNU LGPL 3; bleak (MIT license) "
                                 + "for Bluetooth; and qasync (BSD license). Fonts: Barlow Semi Condensed and DSEG7 Classic, "
                                 + "under the SIL Open Font License 1.1." }
                }
            }
        }
        Text { x: 320 * page.u; y: 22 * page.u; text: "About"; color: page.cream
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 24 * page.u } }
    }
}
