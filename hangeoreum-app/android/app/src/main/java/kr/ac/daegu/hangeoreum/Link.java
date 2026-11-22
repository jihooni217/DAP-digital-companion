package kr.ac.daegu.hangeoreum;

import java.net.URL;
import java.util.regex.Pattern;

final class Link {
    private static final Pattern PIN = Pattern.compile("[a-f0-9]{64}");
    private static final Pattern TOKEN = Pattern.compile("[A-Za-z0-9_-]{30,48}");
    final String ip, pin, credential;
    final int port;

    private Link(String ip, int port, String pin, String credential) {
        this.ip = ip;
        this.port = port;
        this.pin = pin;
        this.credential = credential;
    }

    static Link read(String text) {
        String[] fields = text.trim().split("\\|", -1);
        if (fields.length != 5 || !"HG4".equals(fields[0]) || !privateIp(fields[1])
                || !fields[2].matches("[0-9]{1,5}") || !PIN.matcher(fields[3]).matches()
                || !TOKEN.matcher(fields[4]).matches()) {
            throw new IllegalArgumentException("Pairing link format");
        }
        int port = Integer.parseInt(fields[2]);
        if (port < 1024 || port > 65535) throw new IllegalArgumentException("Port range");
        return new Link(fields[1], port, fields[3], fields[4]);
    }

    private static boolean privateIp(String address) {
        if (!address.matches("(0|[1-9][0-9]{0,2})(\\.(0|[1-9][0-9]{0,2})){3}")) return false;
        String[] parts = address.split("\\.");
        int a = Integer.parseInt(parts[0]), b = Integer.parseInt(parts[1]);
        for (String part : parts) if (Integer.parseInt(part) > 255) return false;
        return a == 10 || (a == 172 && b >= 16 && b <= 31)
                || (a == 192 && b == 168) || (a == 169 && b == 254);
    }

    Link withToken(String value) {
        if (!TOKEN.matcher(value).matches()) throw new IllegalArgumentException("Pairing token format");
        return new Link(ip, port, pin, value);
    }

    URL url(String path) throws java.net.MalformedURLException {
        return new URL("https", ip, port, path);
    }

    String packed() {
        return "HG4|" + ip + "|" + port + "|" + pin + "|" + credential;
    }
}
