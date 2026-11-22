package kr.ac.daegu.hangeoreum;

import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.SSLException;
import org.json.JSONException;
import org.json.JSONObject;

final class LanApi {
    static final class Failure extends Exception {
        final String code, diagnostic;
        final boolean linkFailure;
        Failure(String code, String display, String diagnostic, boolean linkFailure) {
            super(display);
            this.code = code;
            this.diagnostic = diagnostic;
            this.linkFailure = linkFailure;
        }
    }

    static JSONObject call(LanTransport transport, Link link, String path,
                           JSONObject data, boolean authenticated) throws Failure {
        try {
            byte[] body = data == null ? null : data.toString().getBytes(StandardCharsets.UTF_8);
            LanTransport.Result reply = transport.call(link, path, body, authenticated);
            JSONObject json = new JSONObject(new String(reply.data, StandardCharsets.UTF_8));
            if (reply.status != 200) {
                JSONObject error = json.getJSONObject("error");
                String code = error.getString("code");
                throw new Failure(code, error.getString("message"), error.toString(), "auth".equals(code));
            }
            return json;
        } catch (Failure error) {
            throw error;
        } catch (SSLException error) {
            throw new Failure("laptop_certificate", "컴퓨터에서 새 QR을 띄우고 다시 연결해 주세요.",
                    "laptop_certificate", true);
        } catch (SocketTimeoutException error) {
            boolean photo = "/api/guide".equals(path);
            throw new Failure(photo ? "guide_timeout" : "laptop_timeout",
                    photo ? "사진 답이 늦어요. 잠시 뒤 다시 해 주세요."
                            : "컴퓨터가 켜져 있는지, 두 기기가 같은 와이파이인지 확인해 주세요.",
                    photo ? "guide_timeout" : "laptop_timeout", !photo);
        } catch (JSONException error) {
            throw new Failure("laptop_reply", "앱과 컴퓨터의 버전을 확인해 주세요.", "laptop_reply", true);
        } catch (Exception error) {
            throw new Failure("laptop_unreachable",
                    "컴퓨터가 켜져 있는지, 두 기기가 같은 와이파이인지 확인해 주세요.",
                    "laptop_unreachable", true);
        }
    }

    static JSONObject fields(Object... pairs) {
        JSONObject json = new JSONObject();
        try {
            for (int i = 0; i < pairs.length; i += 2) json.put((String) pairs[i], pairs[i + 1]);
            return json;
        } catch (JSONException exc) {
            throw new IllegalArgumentException(exc);
        }
    }
}
