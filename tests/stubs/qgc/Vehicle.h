#pragma once
#include "FactGroup.h"
class Vehicle : public FactGroup
{
    Q_OBJECT
public:
    explicit Vehicle(QObject *parent = nullptr) : FactGroup(0, parent) {}
};
