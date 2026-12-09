// Minimal stand-in for MAVSDK's public API, matching the signatures the
// generated code uses (MAVSDK v3). Only for compile checks in tests.
#pragma once
#include <memory>
#include <optional>
#include <ostream>
#include <string>

namespace mavsdk {
class System {};
template <typename... Args> class Handle {};
enum class ComponentType { GroundStation, CompanionComputer, Autopilot };
enum class ConnectionResult { Success, Timeout };
inline std::ostream& operator<<(std::ostream& s, ConnectionResult) { return s; }
class Mavsdk {
public:
    class Configuration {
    public:
        explicit Configuration(ComponentType) {}
    };
    explicit Mavsdk(Configuration) {}
    ConnectionResult add_any_connection(const std::string&) { return ConnectionResult::Success; }
    std::optional<std::shared_ptr<System>> first_autopilot(double) { return std::make_shared<System>(); }
};
} // namespace mavsdk
