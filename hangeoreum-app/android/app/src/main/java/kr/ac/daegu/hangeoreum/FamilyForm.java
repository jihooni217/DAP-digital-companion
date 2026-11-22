package kr.ac.daegu.hangeoreum;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.SystemClock;
import android.text.InputFilter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.json.JSONObject;
import static kr.ac.daegu.hangeoreum.Ui.*;

final class FamilyForm {
    interface Saved { void add(JSONObject row) throws Exception; }
    private FamilyForm() {}

    static void open(Activity screen, Ui ui, List<MainActivity.Task> tasks, Saved onSave) {
        List<MainActivity.Task> availableTasks = new ArrayList<>(tasks);
        ScrollView scrolling = new ScrollView(screen);
        LinearLayout body = ui.column();
        body.setPadding(ui.dp(19), ui.dp(12), ui.dp(19), ui.dp(12));
        scrolling.addView(body);
        body.addView(ui.text("이름 대신 번호를 적어 주세요. 예 P01", 17, INK, false));
        EditText person = new EditText(screen);
        ui.textSize(person, 17);
        person.setSingleLine();
        person.setHint("P01");
        person.setFilters(new InputFilter[]{new InputFilter.LengthFilter(5)});
        body.addView(person);
        Spinner source = add(body, ui, "기록 종류", new String[]{"연습 기록", "실제로 함께 해 본 기록"}, 0);
        Spinner age = add(body, ui, "나이", new String[]{"50대 이하", "60대", "70대", "80대 이상"}, 0);
        Spinner device = add(body, ui, "휴대폰", new String[]{"갤럭시", "다른 휴대폰"}, 0);
        Spinner task = add(body, ui, "해 본 일", availableTasks.stream().map(t -> t.name).toArray(String[]::new), 0);
        Spinner condition = add(body, ui, "한 방법", new String[]{"혼자 해 봄", "한 걸음과 함께 해 봄"}, 1);
        Spinner outcome = add(body, ui, "결과", new String[]{"결과 고르기", "혼자 끝냄", "도움받아 끝냄", "중간에 멈춤"}, 0);
        final long[] started = {0, 0};
        final TextView elapsed = ui.text("걸린 시간 · 0초", 16, INK, true);
        body.addView(elapsed);
        Button timer = ui.button("시간 재기", R.drawable.ic_time, SOFT, ACCENT, () -> {});
        timer.setOnClickListener(v -> {
            if (started[0] == 0) {
                started[0] = SystemClock.elapsedRealtime();
                timer.setText("시간 재기 끝내기");
                elapsed.setText("시간 재는 중");
            } else {
                started[1] = Math.min(7200, (SystemClock.elapsedRealtime() - started[0]) / 1000);
                started[0] = 0;
                timer.setText("시간 다시 재기");
                elapsed.setText("걸린 시간 · " + started[1] + "초");
            }
        });
        body.addView(timer);
        String[] labels = {"도움을 물어본 횟수", "잘못 누른 횟수", "안내가 멈춘 횟수", "안내가 틀린 횟수"};
        int[] counts = new int[4];
        for (int i = 0; i < labels.length; i++) {
            int index = i;
            LinearLayout row = ui.row();
            TextView count = ui.text(labels[i] + " 0", 16, INK, false);
            row.addView(count, new LinearLayout.LayoutParams(0, -2, 1));
            for (int change : new int[]{-1, 1}) {
                Button button = ui.button(change < 0 ? "−" : "+",
                        change < 0 ? R.drawable.ic_minus : R.drawable.ic_plus, SOFT, ACCENT, () -> {
                    counts[index] = Math.max(0, Math.min(99, counts[index] + change));
                    count.setText(labels[index] + " " + counts[index]);
                });
                button.setText("");
                button.setPadding(0, 0, 0, 0);
                button.setGravity(android.view.Gravity.CENTER);
                button.setCompoundDrawablesRelativeWithIntrinsicBounds(
                        null, screen.getDrawable(change < 0 ? R.drawable.ic_minus : R.drawable.ic_plus), null, null);
                button.setCompoundDrawablePadding(0);
                button.setContentDescription(labels[i] + (change < 0 ? " 줄이기" : " 늘리기"));
                row.addView(button, new LinearLayout.LayoutParams(ui.height(48), ui.height(54)));
            }
            body.addView(row);
        }
        CheckBox consent = new CheckBox(screen);
        consent.setText("함께 해 본 분이 기록에 동의했어요.");
        ui.textSize(consent, 16);
        body.addView(consent);
        TextView error = ui.text("", 15, RED, false);
        body.addView(error);
        AlertDialog dialog = new AlertDialog.Builder(screen).setTitle("함께 해 본 일 적기")
                .setView(scrolling).setNegativeButton("닫기", null).setPositiveButton("저장", null).create();
        dialog.setOnShowListener(v -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(click -> {
            String id = person.getText().toString().trim().toUpperCase(Locale.ROOT);
            if (!id.matches("P[0-9]{2,4}")) { error.setText("함께 한 분의 번호를 적어 주세요. 예 P01"); return; }
            if (outcome.getSelectedItemPosition() == 0) { error.setText("결과를 골라 주세요."); return; }
            boolean live = source.getSelectedItemPosition() == 1;
            if (live && !consent.isChecked()) { error.setText("함께 한 분에게 기록해도 되는지 물어보세요."); return; }
            long seconds = started[0] == 0 ? started[1]
                    : Math.min(7200, (SystemClock.elapsedRealtime() - started[0]) / 1000);
            JSONObject value = LanApi.fields("id", UUID.randomUUID().toString().replace("-", ""),
                    "data_source", live ? "user_test" : "mock_test", "kind", "family",
                    "participant", id, "age_band", selected(age, "under60", "60s", "70s", "80plus"),
                    "device", selected(device, "galaxy", "other"),
                    "task_id", availableTasks.get(task.getSelectedItemPosition()).id,
                    "condition", selected(condition, "alone", "with_app"),
                    "outcome", selected(outcome, "", "independent", "with_help", "stopped"),
                    "consent", live && consent.isChecked(), "actual_observation", live,
                    "seconds", seconds, "hints", counts[0], "wrong_taps", counts[1],
                    "gate_stops", counts[2], "wrong_guides", counts[3],
                    "saved_at", Instant.now().toString(), "sent", false);
            try { onSave.add(value); dialog.dismiss(); }
            catch (Exception exc) { error.setText("휴대폰의 저장 공간을 확인해 주세요."); }
        }));
        dialog.show();
    }

    private static String selected(Spinner spinner, String... values) {
        return values[spinner.getSelectedItemPosition()];
    }

    private static Spinner add(LinearLayout box, Ui ui, String title, String[] values, int index) {
        ui.gap(box, 9);
        box.addView(ui.text(title, 16, INK, true));
        Spinner item = ui.spinner(values, index);
        box.addView(item);
        return item;
    }
}
