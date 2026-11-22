package kr.ac.daegu.hangeoreum;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.RGBLuminanceSource;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.awt.image.BufferedImage;
import java.io.File;
import java.nio.file.Files;
import java.util.Base64;
import java.io.InterruptedIOException;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicReference;
import javax.imageio.ImageIO;
import javax.net.ssl.SSLException;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class TransportCheck {
    private static int checks;
    private static final Pattern TOKEN = Pattern.compile("\"token\"\\s*:\\s*\"([A-Za-z0-9_-]+)\"");
    private static final Pattern SESSION = Pattern.compile("\"session\"\\s*:\\s*\"([a-f0-9]+-[0-9]+)\"");

    private static void check(boolean value, String label) {
        if (!value) throw new AssertionError(label);
        checks++;
    }

    private static String content(LanTransport.Result result) {
        return new String(result.data, StandardCharsets.UTF_8);
    }

    private static String match(Pattern pattern, String value) {
        Matcher found = pattern.matcher(value);
        if (!found.find()) throw new AssertionError("Expected fields");
        return found.group(1);
    }

    public static void main(String[] args) throws Exception {
        BufferedImage rendered = ImageIO.read(new File(args[0]));
        int width = rendered.getWidth(), height = rendered.getHeight();
        int[] pixels = rendered.getRGB(0, 0, width, height, null, 0, width);
        String qr = new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(
                new RGBLuminanceSource(width, height, pixels)))).getText();
        Link offered = Link.read(qr);
        check(qr.equals(offered.packed()), "Roundtrip decoded QR");
        for (String bad : new String[]{"127.0.0.1", "8.8.8.8", "192.168.255.256", "192.168.01.1", "example.org"}) {
            try {
                Link.read("HG4|" + bad + "|" + offered.port + "|" + offered.pin + "|" + offered.credential);
                throw new AssertionError("Accepted endpoint outside private IPv4");
            } catch (IllegalArgumentException expected) { check(true, "Reject " + bad); }
        }
        // Production QR parsing stays private-IPv4-only. Host tests use local loopback
        // because the execution sandbox cannot route its own non-loopback address.
        java.lang.reflect.Constructor<Link> constructor = Link.class.getDeclaredConstructor(
                String.class, int.class, String.class, String.class);
        constructor.setAccessible(true);
        offered = constructor.newInstance("127.0.0.1", offered.port, offered.pin, offered.credential);
        LanTransport transport = new LanTransport();
        check(transport.call(offered, "/api/health", null, false).status == 401, "Protected health");
        String key = "{\"secret\":\"" + offered.credential
                + "\",\"device_id\":\"10a7462a8a474b11ba8974888bbf88a7\"}";
        LanTransport.Result response = transport.call(offered, "/api/pair", key.getBytes(StandardCharsets.UTF_8), false);
        check(response.status == 200, "Pair over pinned LAN TLS");
        Link link = offered.withToken(match(TOKEN, content(response)));
        check(transport.call(offered, "/api/pair", key.getBytes(StandardCharsets.UTF_8), false).status == 403,
                "One-time QR");
        LanTransport.Result health = transport.call(link, "/api/health", null, true);
        check(health.status == 200 && content(health).contains("\"practice\""), "Session status");
        check(content(transport.call(link, "/api/tasks", null, true)).contains("글씨 키우기"), "Task list");
        String session = match(SESSION, content(health));
        String body = "{\"task_id\":\"T002\",\"context\":\"settings\",\"request_id\":\"bf3c96d56ec9475c9b71607e7403910c\","
                + "\"privacy_checked\":true,\"fixture\":\"settings\",\"session\":\"" + session
                + "\",\"photo\":\"" + Base64.getEncoder().encodeToString(Files.readAllBytes(new File(args[1]).toPath())) + "\"}";
        byte[] photo = body.getBytes(StandardCharsets.UTF_8);
        check(content(transport.call(link, "/api/guide", photo, true)).contains("디스플레이"), "Java photo request");
        String voice = "{\"guide_id\":\"bf3c96d56ec9475c9b71607e7403910c\",\"session\":\"" + session + "\"}";
        check(content(transport.call(link, "/api/speak", voice.getBytes(StandardCharsets.UTF_8),
                true)).contains("디스플레이"), "Approved text only");
        check(transport.call(link, "/api/guide", photo, true).status == 409, "Duplicate photo request");
        Link wrong = constructor.newInstance("127.0.0.1", link.port, link.pin.replaceAll(".", "0"), link.credential);
        try {
            transport.call(wrong, "/api/health", null, true);
            throw new AssertionError("Accepted mismatched certificate");
        } catch (SSLException expected) { check(true, "Reject wrong pin"); }
        transport.cancel();
        try {
            transport.call(link, "/api/health", null, true);
            throw new AssertionError("Sent cancelled job");
        } catch (InterruptedIOException expected) { check(true, "Reject cancelled job"); }
        check(new LanTransport().call(link, "/api/health", null, true).status == 200, "Fresh operation after cancel");
        System.out.println("Java LAN/QR checks passed: " + checks);
    }
}
