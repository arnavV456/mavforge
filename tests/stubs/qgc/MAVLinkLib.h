// Mirrors QGC's src/MAVLink/MAVLinkLib.h: mavlink headers with their warnings silenced.
#pragma once
#ifdef __GNUC__
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Waddress-of-packed-member"
#endif
#include <mavlink.h>
#ifdef __GNUC__
#pragma GCC diagnostic pop
#endif
