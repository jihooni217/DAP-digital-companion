package kr.ac.daegu.hangeoreum;

import android.content.Context;
import android.content.SharedPreferences;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

final class Journal {
    private static final String[] SOURCES = {"mock_test", "model_test", "user_test", "operational"};
    private final Context context;
    private final SharedPreferences storage;

    Journal(Context context) {
        this.context = context;
        storage = context.getSharedPreferences("records_v4", 0);
    }

    synchronized JSONArray rows(String source) throws Exception {
        if ("legacy".equals(source)) {
            return new JSONArray(context.getSharedPreferences("local_records", 0).getString("rows", "[]"));
        }
        return new JSONArray(storage.getString(source, "[]"));
    }

    synchronized void add(JSONObject row) throws Exception {
        String source = row.getString("data_source"), id = row.getString("id");
        JSONArray entries = rows(source);
        for (int i = 0; i < entries.length(); i++) {
            if (id.equals(entries.getJSONObject(i).optString("id"))) return;
        }
        if (entries.length() >= 3000) throw new IllegalStateException("Record limit");
        entries.put(row);
        if (!storage.edit().putString(source, entries.toString()).commit()) {
            throw new java.io.IOException("Cannot save record");
        }
    }

    synchronized List<JSONObject> pending() throws Exception {
        List<JSONObject> result = new ArrayList<>();
        for (String source : new String[]{"mock_test", "user_test"}) {
            JSONArray entries = rows(source);
            for (int i = 0; i < entries.length(); i++) {
                JSONObject row = entries.getJSONObject(i);
                if ("family".equals(row.optString("kind")) && !row.optBoolean("sent")) result.add(row);
            }
        }
        return result;
    }

    synchronized void markSent(String source, String id) throws Exception {
        JSONArray entries = rows(source);
        for (int i = 0; i < entries.length(); i++) {
            JSONObject row = entries.getJSONObject(i);
            if (id.equals(row.optString("id"))) {
                row.put("sent", true);
                if (!storage.edit().putString(source, entries.toString()).commit()) {
                    throw new java.io.IOException("Cannot save sync state");
                }
                return;
            }
        }
    }

    synchronized String export(boolean legacy) throws Exception {
        if (legacy) return LanApi.fields("source", "legacy_0.3", "records", rows("legacy")).toString(2);
        JSONObject groups = new JSONObject();
        for (String source : SOURCES) groups.put(source, rows(source));
        return LanApi.fields("schema", 4, "groups", groups).toString(2);
    }
}
