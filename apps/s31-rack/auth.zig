// C ABI to Zig 0.14.1's standard library. See ZIG-LICENSE.
const std = @import("std");
const Hmac = std.crypto.auth.hmac.sha2.HmacSha256;
export fn rack_mac(out: *[32]u8, key: *const [32]u8, msg: [*]const u8, n: usize) void {
    Hmac.create(out, msg[0..n], key);
}
export fn rack_equal(a: *const [32]u8, b: *const [32]u8) c_int {
    return @intFromBool(std.crypto.timing_safe.eql([32]u8, a.*, b.*));
}
