// Test stand-in for QGroundControl's Fact.h: only the API the generated code uses,
// with the signatures of QGC master (src/FactSystem/Fact.h, FactMetaData.h).
#pragma once
#include <QtCore/QObject>
#include <QtCore/QString>
#include <QtCore/QVariant>

class FactMetaData : public QObject
{
    Q_OBJECT
public:
    enum ValueType_t {
        valueTypeUint8, valueTypeInt8, valueTypeUint16, valueTypeInt16, valueTypeUint32, valueTypeInt32,
        valueTypeUint64, valueTypeInt64, valueTypeFloat, valueTypeDouble, valueTypeString, valueTypeBool,
        valueTypeElapsed, valueTypeCustom,
    };
};

class Fact : public QObject
{
    Q_OBJECT
public:
    explicit Fact(QObject *parent = nullptr) : QObject(parent) {}
    explicit Fact(int componentId, const QString &name, FactMetaData::ValueType_t type, QObject *parent = nullptr)
        : QObject(parent) { Q_UNUSED(componentId); Q_UNUSED(name); Q_UNUSED(type); }
    void setRawValue(const QVariant &value) { Q_UNUSED(value); }
};
