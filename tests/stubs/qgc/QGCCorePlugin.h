// Test stand-in for QGroundControl's QGCCorePlugin.h (QGC master signatures).
#pragma once
#include "MAVLinkLib.h"
#include <QtCore/QObject>
#include <QtQml/QQmlApplicationEngine>

class LinkInterface;
class Vehicle;

class QGCCorePlugin : public QObject
{
    Q_OBJECT
public:
    explicit QGCCorePlugin(QObject *parent = nullptr) : QObject(parent) {}
    virtual bool mavlinkMessage(Vehicle *vehicle, LinkInterface *link, const mavlink_message_t &message)
    { Q_UNUSED(vehicle); Q_UNUSED(link); Q_UNUSED(message); return true; }
    virtual QQmlApplicationEngine *createQmlApplicationEngine(QObject *parent) { return new QQmlApplicationEngine(parent); }
    virtual void destroyQmlApplicationEngine(QQmlApplicationEngine *qmlEngine) { delete qmlEngine; }
};
