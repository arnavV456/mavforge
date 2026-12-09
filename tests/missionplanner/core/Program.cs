using System;
using System.IO;
using System.Linq;
using System.Reflection;

static class Program
{
    // args: frames.txt  (one hex frame per line)
    // Prints, for each frame, the parse result before and after Dialect.Register(),
    // then frames that Mission Planner's own encoder makes from the dialect structs.
    static int Main(string[] args)
    {
        var dialect = AppDomain.CurrentDomain.GetAssemblies()
            .SelectMany(a => a.GetTypes()).Single(t => t.Name == "Dialect" && t.Namespace != null && t.Namespace.StartsWith("Mavforge."));
        var register = dialect.GetMethod("Register");
        var describe = dialect.GetMethod("Describe");
        var frames = File.ReadAllLines(args[0]).Where(l => l.Trim().Length > 0).ToArray();

        foreach (var hex in frames)
            Console.WriteLine("before " + (new MAVLink.MavlinkParse().ReadPacket(new MemoryStream(Convert.FromHexString(hex.Trim()))) == null ? "dropped" : "parsed"));

        Console.WriteLine("register " + register.Invoke(null, null));
        Console.WriteLine("register-again " + register.Invoke(null, null));

        foreach (var hex in frames)
        {
            var msg = new MAVLink.MavlinkParse().ReadPacket(new MemoryStream(Convert.FromHexString(hex.Trim())));
            if (msg == null) { Console.WriteLine("decoded NULL"); continue; }
            var fields = (System.Collections.Generic.List<System.Collections.Generic.KeyValuePair<string, string>>)describe.Invoke(null, new object[] { msg });
            Console.WriteLine("decoded " + msg.msgtypename + " " + string.Join(";", fields.Select(kv => kv.Key + "=" + kv.Value)));
        }

        // Re-encode each decoded struct with Mission Planner's encoder (same header values).
        foreach (var hex in frames)
        {
            var bytes = Convert.FromHexString(hex.Trim());
            var msg = new MAVLink.MavlinkParse().ReadPacket(new MemoryStream(bytes));
            var again = new MAVLink.MavlinkParse().GenerateMAVLinkPacket20((MAVLink.MAVLINK_MSG_ID)msg.msgid, msg.data, false,
                msg.sysid, msg.compid, msg.seq);
            Console.WriteLine("reencoded " + Convert.ToHexString(again).ToLowerInvariant());
        }
        return 0;
    }
}
