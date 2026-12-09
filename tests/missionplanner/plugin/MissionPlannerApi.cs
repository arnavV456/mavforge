// Compile-only stand-ins for the parts of Mission Planner's host API the generated
// plugin uses. Every signature is copied from Mission Planner's source:
//   Plugin/Plugin.cs, ExtLibs/ArduPilot/Mavlink/MAVLinkInterface.cs, MAVState.cs,
//   ExtLibs/ArduPilot/CurrentState.cs. Bodies are empty: this checks that the
// plugin compiles against that API; behaviour is tested with the real MAVLink library.
using System;
using System.Collections.Generic;
using System.Windows.Forms;

namespace MissionPlanner
{
    public class MainV2 : Form
    {
        public static MAVLinkInterface comPort = new MAVLinkInterface();
    }

    public class MAVLinkInterface : MAVLink
    {
        public event EventHandler<MAVLinkMessage> OnPacketReceived { add { } remove { } }
        public MAVState MAV { get { return null; } }
        public void sendPacket(object indata, uint sysid, int compid) { }
        public bool doCommand(uint sysid, byte compid, MAV_CMD actionid, float p1, float p2, float p3,
            float p4, float p5, float p6, float p7, bool requireack = true, Action uicallback = null) { return true; }
    }

    public class MAVState
    {
        public uint sysid { get; set; }
        public byte compid { get; set; } = 0;
        public CurrentState cs = new CurrentState();
    }

    public class CurrentState
    {
        public static Dictionary<string, string> custom_field_names = new Dictionary<string, string>();
        public float customfield0 { get; set; }
        public float customfield1 { get; set; }
        public float customfield19 { get; set; }
    }
}

namespace MissionPlanner.Plugin
{
    public abstract class Plugin
    {
        public PluginHost Host { get; internal set; }
        public abstract string Name { get; }
        public abstract string Version { get; }
        public abstract string Author { get; }
        public abstract bool Init();
        public abstract bool Loaded();
        public virtual bool Loop() { return true; }
        public virtual float loopratehz { get; set; }
        public abstract bool Exit();
    }

    public class PluginHost
    {
        public MAVLinkInterface comPort { get { return MainV2.comPort; } }
        public ContextMenuStrip FDMenuMap { get { return null; } }
    }
}
