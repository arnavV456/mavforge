// Test stand-in for QGroundControl's FactGroup.h (QGC master signatures).
#pragma once
#include "Fact.h"
#include "MAVLinkLib.h"
#include <QtCore/QStringList>

class Vehicle;

class FactGroup : public QObject
{
    Q_OBJECT
public:
    explicit FactGroup(int updateRateMsecs, const QString &metaDataFile, QObject *parent = nullptr, bool ignoreCamelCase = false)
        : QObject(parent) { Q_UNUSED(updateRateMsecs); Q_UNUSED(metaDataFile); Q_UNUSED(ignoreCamelCase); }
    explicit FactGroup(int updateRateMsecs, QObject *parent = nullptr, bool ignoreCamelCase = false)
        : QObject(parent) { Q_UNUSED(updateRateMsecs); Q_UNUSED(ignoreCamelCase); }
    virtual void handleMessage(Vehicle * /*vehicle*/, const mavlink_message_t & /*message*/) {}
protected:
    void _addFact(Fact *fact, const QString &name) { Q_UNUSED(fact); Q_UNUSED(name); }
    void _addFact(Fact *fact) { Q_UNUSED(fact); }
    void _addFactGroup(FactGroup *factGroup, const QString &name) { Q_UNUSED(factGroup); Q_UNUSED(name); }
    void _setTelemetryAvailable(bool telemetryAvailable) { Q_UNUSED(telemetryAvailable); }
};
