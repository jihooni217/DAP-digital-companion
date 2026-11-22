package kr.ac.daegu.hangeoreum;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InterruptedIOException;
import java.io.OutputStream;
import java.net.Proxy;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

final class LanTransport {
    static final class Result {
        final int status;
        final byte[] data;
        Result(int status, byte[] data) { this.status = status; this.data = data; }
    }

    private HttpsURLConnection active;
    private boolean cancelled;

    synchronized void cancel() {
        cancelled = true;
        HttpsURLConnection connection = active;
        if (connection != null) {
            // A disconnect may touch the socket. Leave the caller's UI thread free.
            new Thread(connection::disconnect, "hangeoreum-cancel").start();
        }
    }

    private synchronized void attach(HttpsURLConnection connection) throws InterruptedIOException {
        if (cancelled) throw new InterruptedIOException("Cancelled");
        active = connection;
    }

    private synchronized void detach(HttpsURLConnection connection) {
        if (active == connection) active = null;
    }

    Result call(Link link, String path, byte[] body, boolean auth) throws Exception {
        HttpsURLConnection connection = (HttpsURLConnection) link.url(path).openConnection(Proxy.NO_PROXY);
        attach(connection);
        try {
            SSLContext ssl = SSLContext.getInstance("TLS");
            ssl.init(null, new TrustManager[]{new PinnedCertificate(link.pin)}, null);
            connection.setSSLSocketFactory(ssl.getSocketFactory());
            // The certificate fingerprint identifies the laptop independently of its changeable LAN IP.
            connection.setHostnameVerifier((name, session) -> link.ip.equals(name));
            connection.setInstanceFollowRedirects(false);
            connection.setUseCaches(false);
            connection.setConnectTimeout(4500);
            connection.setReadTimeout("/api/guide".equals(path) ? 47000 : 6500);
            connection.setRequestProperty("Accept", "application/json");
            if (auth) connection.setRequestProperty("Authorization", "Bearer " + link.credential);
            if (body != null) {
                connection.setRequestMethod("POST");
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json");
                connection.setFixedLengthStreamingMode(body.length);
                try (OutputStream out = connection.getOutputStream()) { out.write(body); }
            }
            int code = connection.getResponseCode();
            InputStream stream = code >= 400 ? connection.getErrorStream() : connection.getInputStream();
            ByteArrayOutputStream result = new ByteArrayOutputStream();
            if (stream != null) {
                try (InputStream in = stream) {
                    byte[] buffer = new byte[4096];
                    int n;
                    while ((n = in.read(buffer)) != -1) {
                        if (result.size() + n > 512 * 1024) throw new java.io.IOException("LAN reply too large");
                        result.write(buffer, 0, n);
                    }
                }
            }
            return new Result(code, result.toByteArray());
        } finally {
            detach(connection);
            connection.disconnect();
        }
    }

    private static final class PinnedCertificate implements X509TrustManager {
        private final byte[] expected = new byte[32];
        PinnedCertificate(String hex) {
            for (int i = 0; i < expected.length; i++) {
                expected[i] = (byte) Integer.parseInt(hex.substring(2 * i, 2 * i + 2), 16);
            }
        }
        @Override public void checkServerTrusted(X509Certificate[] chain, String authType)
                throws CertificateException {
            if (chain == null || chain.length != 1) throw new CertificateException("LAN certificate");
            chain[0].checkValidity();
            try {
                byte[] actual = MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded());
                if (!MessageDigest.isEqual(expected, actual)) throw new CertificateException("LAN pin");
            } catch (java.security.NoSuchAlgorithmException exc) {
                throw new CertificateException(exc);
            }
        }
        @Override public void checkClientTrusted(X509Certificate[] chain, String authType)
                throws CertificateException { throw new CertificateException("Server certificates only"); }
        @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
    }
}
