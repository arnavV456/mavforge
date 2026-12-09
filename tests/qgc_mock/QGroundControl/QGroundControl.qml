// Test double for QGC's QGroundControl singleton. Builds one fake vehicle whose
// mavforgeFactGroup() mirrors the generated fact groups, from the JSON spec the
// harness passes in as the `mockSpec` context property.
pragma Singleton
import QtQuick

QtObject {
    id: root

    property QtObject multiVehicleManager: QtObject { property var activeVehicle: ({ name: "vehicle1" }) }
    property QtObject corePlugin: QtObject {
        function mavforgeFactGroup(vehicle) { return root._dialectGroup }
    }

    property var _dialectGroup: null

    property Component _factComponent: Component {
        QtObject {
            property string name
            property string shortDescription
            property string units
            property var    rawValue: 0
            property bool   typeIsString: false
            property int    decimalPlaces: 0
            property var    enumStrings: []
            property var    enumValues: []
            readonly property string enumOrValueString: {
                const i = enumValues.indexOf(Number(rawValue))
                if (enumStrings.length) return i >= 0 ? enumStrings[i] : String(rawValue)
                return Number(rawValue).toFixed(decimalPlaces)
            }
        }
    }
    property Component _groupComponent: Component {
        QtObject {
            property bool telemetryAvailable: true
            property var  factNames: []
            property var  facts: ({})
            property var  groups: ({})
            function getFact(n) { return facts[n] }
            function getFactGroup(n) { return groups[n] || null }
        }
    }

    property Timer _walk: Timer {
        interval: 40; running: true; repeat: true
        onTriggered: {
            const groups = root._dialectGroup ? root._dialectGroup.groups : {}
            for (const g in groups) {
                for (const n of groups[g].factNames) {
                    const f = groups[g].facts[n]
                    if (f.typeIsString || f.enumStrings.length) continue
                    const t = Date.now() / 900 + n.length
                    const base = f.decimalPlaces ? 40 : 30
                    let v = base + 12 * Math.sin(t) + 4 * Math.sin(t * 3.1)
                    f.rawValue = f.decimalPlaces ? v : Math.round(v)
                }
            }
        }
    }

    Component.onCompleted: {
        const spec = JSON.parse(mockSpec)
        const top = _groupComponent.createObject(root)
        const groups = {}
        for (const msg of spec.messages) {
            const g = _groupComponent.createObject(root, { telemetryAvailable: msg.live })
            const facts = {}
            for (const m of msg.facts) {
                facts[m.name] = _factComponent.createObject(root, {
                    name: m.name, shortDescription: m.shortDesc || m.name, units: m.units || "",
                    typeIsString: m.type === "string", decimalPlaces: m.decimalPlaces || 0,
                    enumStrings: m.enumStrings ? m.enumStrings.split(",") : [],
                    enumValues: m.enumValues ? m.enumValues.split(",").map(Number) : [],
                    rawValue: m.type === "string" ? "nominal" : (m.enumValues ? Number(m.enumValues.split(",")[1] || 0) : 0),
                })
            }
            g.facts = facts
            g.factNames = msg.facts.map(m => m.name)
            groups[msg.group] = g
        }
        top.groups = groups
        _dialectGroup = top
    }
}
