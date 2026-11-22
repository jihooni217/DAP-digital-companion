package kr.ac.daegu.hangeoreum;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.net.Uri;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputFilter;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.AdapterView;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;
import static kr.ac.daegu.hangeoreum.Ui.*;

public final class MainActivity extends Activity {
    private static final int SCAN = 80, PHOTO = 81, EXPORT = 82;
    private static final String[] CONTEXT_LABELS = {"화면 종류 고르기", "카톡·일반 화면", "휴대폰 설정",
            "수상한 문자·링크", "돈 내는 화면", "비밀번호나 내 정보"};
    private static final String[] CONTEXTS = {"unknown", "general", "settings", "message", "financial", "authentication"};
    private static final String[] SOURCES = {"mock_test", "model_test", "user_test", "operational", "legacy"};
    private static final String[] HISTORY_LABELS = {"연습", "AI 사용", "함께 해 본 일", "기기에서 멈춘 일", "이전 앱 기록"};

    static final class Task {
        final String id, name;
        final boolean high;
        Task(String id, String name, boolean high) { this.id = id; this.name = name; this.high = high; }
    }

    private static final List<Task> DEFAULT_TASKS = Arrays.asList(
            new Task("T001", "카톡으로 사진 보내기", false), new Task("T002", "글씨 키우기", false),
            new Task("T003", "전화번호 저장하기", false), new Task("T004", "앱 깔기", false),
            new Task("T005", "와이파이 연결하기", false), new Task("T006", "기차 자리 고르기", false),
            new Task("T007", "병원 예약 보기", false), new Task("T008", "등본 받기", true),
            new Task("T009", "돈 보내기", true), new Task("T010", "수상한 문자 보기", true));

    private static final String[][] FIXTURES = {
            {"settings", "설정 첫 화면", "T002"}, {"font_menu", "화면 설정", "T002"},
            {"font_size", "글씨 크기", "T002"}, {"safe_install", "앱 깔기", "T004"},
            {"missing_button", "누를 곳 찾기", "T002"}, {"smishing", "수상한 문자", "T010"},
            {"finance", "돈 보내기", "T009"}, {"abstain", "흐린 화면", "T002"},
            {"malformed", "AI 답 오류", "T002"}, {"kakao_chat", "카톡 대화방", "T001"},
            {"kakao_album", "카톡 사진 메뉴", "T001"}, {"kakao_send", "카톡 사진 한 장 선택", "T001"}
    };

    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService work = Executors.newFixedThreadPool(3);
    private final ExecutorService monitorWork = Executors.newSingleThreadExecutor();
    private final List<Task> tasks = new ArrayList<>(DEFAULT_TASKS);
    private Ui ui;
    private Journal journal;
    private LinearLayout root, content, navigation;
    private ScrollView scroll;
    private TextView connectionBadge;
    private String renderedScreen;
    private Link link;
    private JSONObject health, result;
    private Task task;
    private Photo photo;
    private Bitmap resultPreview;
    private GuideSpeech voice;
    private String voiceMessage = "";
    private boolean offerVoiceSetup;
    private LanApi.Failure issue;
    private LanTransport operation;
    private boolean connected, foreground, polling, privacy, targetConfirmed, recordsLegacyExport;
    private String page = "home", busy = "", context = "unknown", message = "", session = "";
    private int step = 1, historyIndex = 0, linkVersion = 0;
    private long requestGeneration;
    private String deviceId;
    private boolean waitingPicker;

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        ui = new Ui(this);
        journal = new Journal(this);
        android.content.SharedPreferences device = getSharedPreferences("device_v4", 0);
        deviceId = device.getString("device", "");
        if (deviceId.isEmpty()) {
            deviceId = UUID.randomUUID().toString().replace("-", "");
            device.edit().putString("device", deviceId).apply();
        }
        try {
            String value = PairingVault.load(this);
            if (!value.isEmpty()) link = Link.read(value);
        } catch (Exception exc) {
            message = "저장한 연결을 다시 열어 주세요.";
        }
        if (saved != null) {
            recordsLegacyExport = saved.getBoolean("exportLegacy");
            String pickerTask = saved.getString("pickerTask");
            if (pickerTask != null) {
                task = new Task(pickerTask, saved.getString("pickerTaskName", ""), saved.getBoolean("pickerTaskHigh"));
                step = saved.getInt("pickerStep", 1);
                session = saved.getString("pickerSession", "");
                page = "photo";
                waitingPicker = true;
            }
        }
        voice = new GuideSpeech(this, main, (text, setup) -> {
            voiceMessage = text;
            offerVoiceSetup = setup;
            if (foreground && "guide".equals(page) && targetConfirmed) render();
        });
        shell();
        render();
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        out.putBoolean("exportLegacy", recordsLegacyExport);
        // Keep the destination when Android recreates us while the photo picker is open.
        if (waitingPicker && task != null && "photo".equals(page)) {
            out.putString("pickerTask", task.id);
            out.putString("pickerTaskName", task.name);
            out.putBoolean("pickerTaskHigh", task.high);
            out.putInt("pickerStep", step);
            out.putString("pickerSession", session);
        }
        super.onSaveInstanceState(out);
    }

    @Override protected void onResume() {
        super.onResume();
        foreground = true;
        voice.resume();
        if ("guide".equals(page) && targetConfirmed) render();
        main.removeCallbacks(monitor);
        main.post(monitor);
    }

    @Override protected void onPause() {
        foreground = false;
        main.removeCallbacks(monitor);
        content.animate().cancel();
        content.setTranslationY(0f);
        stopVoice();
        super.onPause();
    }

    @Override protected void onDestroy() {
        cancel();
        work.shutdownNow();
        monitorWork.shutdownNow();
        voice.close();
        super.onDestroy();
    }

    private void shell() {
        root = ui.column();
        root.setBackgroundColor(BG);
        Ui.insets(this, root);
        LinearLayout top = ui.row();
        top.setPadding(ui.dp(20), ui.dp(9), ui.dp(20), ui.dp(9));
        top.setBackgroundColor(WHITE);
        ImageView icon = new ImageView(this);
        icon.setImageResource(R.drawable.ic_brand_tile);
        icon.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        top.addView(icon, new LinearLayout.LayoutParams(ui.dp(40), ui.dp(40)));
        TextView title = ui.text("한 걸음", 24, INK, true);
        title.setPadding(ui.dp(10), 0, 0, 0);
        top.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        connectionBadge = ui.text("", 13, ACCENT, true);
        ui.connectionBadge(connectionBadge);
        connectionBadge.setOnClickListener(v -> go("connection"));
        top.addView(connectionBadge);
        root.addView(top);
        addDivider();
        Button displaySize = ui.button("글자·버튼 크기 · " + ui.sizeLevel() + "단계",
                R.drawable.ic_text_size, SOFT, ACCENT, this::chooseDisplaySize);
        displaySize.setMinHeight(ui.height(48));
        LinearLayout.LayoutParams sizeParams = new LinearLayout.LayoutParams(-1, -2);
        sizeParams.setMargins(ui.dp(20), ui.dp(6), ui.dp(20), 0);
        root.addView(displaySize, sizeParams);
        content = ui.column();
        content.setPadding(ui.dp(20), ui.dp(13), ui.dp(20), ui.dp(24));
        scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.addView(content);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        addDivider();
        navigation = ui.row();
        navigation.setBackgroundColor(WHITE);
        navigation.setPadding(ui.dp(8), ui.dp(5), ui.dp(8), ui.dp(6));
        String[] pages = {"home", "history", "connection"};
        String[] labels = {"도움받기", "사용 기록", "컴퓨터 연결"};
        int[] icons = {R.drawable.ic_home, R.drawable.ic_history, R.drawable.ic_laptop};
        for (int i = 0; i < pages.length; i++) {
            String destination = pages[i];
            Button button = ui.navButton(labels[i], icons[i], () -> go(destination));
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, -2, 1);
            params.setMargins(ui.dp(3), 0, ui.dp(3), 0);
            navigation.addView(button, params);
        }
        root.addView(navigation);
        TextView team = ui.text("team 거제야허", 11, MUTED, false);
        team.setGravity(Gravity.CENTER);
        team.setBackgroundColor(WHITE);
        team.setPadding(0, 0, 0, ui.dp(5));
        root.addView(team, new LinearLayout.LayoutParams(-1, -2));
        setContentView(root);
    }

    private void chooseDisplaySize() {
        String[] sizes = {"1단계 · 기본", "2단계 · 크게", "3단계 · 더 크게"};
        new AlertDialog.Builder(this).setTitle("글자와 버튼 크기")
                .setSingleChoiceItems(ui.choices(sizes, true), ui.sizeLevel() - 1, (dialog, choice) -> {
                    dialog.dismiss();
                    if (choice + 1 == ui.sizeLevel()) return;
                    int position = scroll.getScrollY();
                    ui.setSizeLevel(choice + 1);
                    // Rebuild the views without resetting the task, photo, or active request.
                    shell();
                    render();
                    ScrollView updated = scroll;
                    updated.post(() -> updated.scrollTo(0, position));
                    toast("글자와 버튼을 " + (choice + 1) + "단계로 바꿨어요.");
                })
                .setNegativeButton("닫기", null).show();
    }

    private void addDivider() {
        View divider = new View(this);
        divider.setBackgroundColor(DIVIDER);
        root.addView(divider, new LinearLayout.LayoutParams(-1, ui.dp(1)));
    }

    private boolean practice() { return health != null && "practice".equals(health.optString("mode")); }
    private String aiState() { return health == null ? "" : health.optString("ai"); }
    private boolean aiReady() { return "ready".equals(aiState()); }

    private void render() {
        String screen = "guide".equals(page) && targetConfirmed ? "confirmed-guide" : page;
        boolean changed = !screen.equals(renderedScreen);
        boolean animate = changed && renderedScreen != null && foreground;
        renderedScreen = screen;
        if (changed) {
            content.animate().cancel();
            content.setTranslationY(0f);
        }
        connectionBadge.setText(connected ? (practice() ? "컴퓨터 연결됨\n연습 중" : "컴퓨터 연결됨")
                : link == null ? "연결하기" : "컴퓨터 확인");
        connectionBadge.setTextColor(connected ? ACCENT : RED);
        connectionBadge.setSelected(connected);
        if ("connection".equals(page)) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
        content.removeAllViews();
        int selected = "history".equals(page) ? 1 : "connection".equals(page) ? 2 : 0;
        for (int i = 0; i < navigation.getChildCount(); i++) {
            navigation.getChildAt(i).setSelected(i == selected);
        }
        if (!message.isEmpty()) note(message, "", ROSE, RED);
        if (!message.isEmpty() && issue != null && !"connection".equals(page))
            action("문제 내용 보기", R.drawable.ic_info, false, () -> diagnostics(null));
        switch (page) {
            case "connection": connectionPage(); break;
            case "task": taskPage(); break;
            case "written": writtenPage(); break;
            case "photo": photoPage(); break;
            case "guide": guidePage(); break;
            case "stop": stopPage(); break;
            case "done": donePage(); break;
            case "history": historyPage(); break;
            default: homePage(); break;
        }
        if (animate) ui.enterPage(content);
    }

    private void go(String destination) {
        cancel();
        if ("home".equals(destination)) {
            task = null;
            resetPhoto();
            step = 1;
        }
        message = "";
        resultPreview = null;
        page = destination;
        render();
        scroll.scrollTo(0, 0);
    }

    private void resetPhoto() {
        photo = null;
        resultPreview = null;
        result = null;
        privacy = false;
        targetConfirmed = false;
        context = "unknown";
        waitingPicker = false;
    }

    private void heading(String title) { content.addView(ui.text(title, 25, INK, true)); ui.gap(content, 12); }
    private void line(String text) { content.addView(ui.text(text, 17, INK, false)); ui.gap(content, 10); }
    private void action(String label, int icon, boolean primary, Runnable handler) {
        content.addView(ui.button(label, icon, primary ? PRIMARY : SOFT, primary ? INK : ACCENT, handler));
        ui.gap(content, 8);
    }

    private void note(String title, String detail, int bg, int color) {
        LinearLayout card = ui.card(bg);
        card.addView(ui.text(title, 18, color, true));
        if (!detail.isEmpty()) { ui.gap(card, 5); card.addView(ui.text(detail, 16, color, false)); }
        content.addView(card);
        ui.gap(content, 12);
    }

    private void busyBox(String text) {
        note(text, "", SOFT, ACCENT);
        ProgressBar progress = new ProgressBar(this);
        content.addView(progress, new LinearLayout.LayoutParams(-1, ui.dp(38)));
        action("그만 기다리기", R.drawable.ic_close, false, () -> { cancel(); if ("photo".equals(page)) {
            resetPhoto(); message = "새 사진을 골라 주세요.";
        } render(); });
    }

    private void homePage() {
        LinearLayout intro = ui.card(ACCENT);
        intro.addView(ui.text("어떤 도움이 필요하세요?", 25, Color.WHITE, true));
        ui.gap(intro, 8);
        intro.addView(ui.text("글로 순서를 보거나\n지금 화면에서 할 일을 물어보세요.", 17, Color.WHITE, false));
        content.addView(intro);
        ui.gap(content, 14);
        if (!connected) {
            note("글로 순서 보기", "컴퓨터 연결 없이 바로 볼 수 있어요.", SOFT, ACCENT);
        } else if (practice()) {
            note("연습", "준비된 사진으로 해 봐요.", SOFT, ACCENT);
            action("연습 사진 고르기", R.drawable.ic_photo, true, () -> chooseFixture(null));
        } else if (!aiReady()) {
            note(aiTitle(), "키와 AI 시험은 컴퓨터 창에서 할 수 있어요.", SOFT, ACCENT);
            action("연결 상태 보기", R.drawable.ic_info, true, () -> go("connection"));
        } else {
            note("AI 도움", "이름과 전화번호를 가린 사진을 골라 주세요.", SOFT, ACCENT);
        }
        heading("하려는 일 고르기");
        for (Task item : tasks) {
            content.addView(ui.button(item.name + (item.high ? " · 함께 확인" : ""), taskIcon(item.id), WHITE, INK,
                    () -> startTask(item)));
            ui.gap(content, 7);
        }
        if (connected && !practice()) action("다른 일 적기", R.drawable.ic_edit, false, this::customTask);
    }

    private int taskIcon(String id) {
        switch (id) {
            case "T001": return R.drawable.ic_talk_photo;
            case "T002": return R.drawable.ic_text_size;
            case "T003": return R.drawable.ic_contact;
            case "T004": return R.drawable.ic_apps;
            case "T005": return R.drawable.ic_wifi;
            case "T006": return R.drawable.ic_train;
            case "T007": return R.drawable.ic_clinic;
            case "T008": return R.drawable.ic_document;
            case "T009": return R.drawable.ic_money;
            case "T010": return R.drawable.ic_warning;
            default: return R.drawable.ic_edit;
        }
    }

    private void startTask(Task next) {
        cancel();
        task = next;
        resetPhoto();
        step = 1;
        message = "";
        page = TaskHelp.find(next.id) == null ? "photo" : "task";
        render();
        scroll.scrollTo(0, 0);
    }

    private void taskPage() {
        if (task == null) { homePage(); return; }
        TaskHelp help = TaskHelp.find(task.id);
        if (help == null) { photoPage(); return; }
        heading(task.name);
        line(help.purpose);
        action("글로 순서 보기", R.drawable.ic_document, true, () -> go("written"));
        line("사진 없이 볼 수 있도록 미리 준비한 글이에요.");
        if (practice() && hasFixture(task.id)) {
            action("연습 사진으로 해 보기", R.drawable.ic_play, false, () -> chooseFixture(task.id));
        } else if (!task.high && !practice()) {
            action("지금 화면으로 도움받기", R.drawable.ic_photo, false, () -> go("photo"));
            line("찍어 둔 화면을 올리면 지금 할 일 한 가지를 알려 드려요.");
        } else if (!task.high) {
            line("사진으로 도움을 받으려면 컴퓨터에서 ‘AI로 도움받기’를 켜 주세요.");
        }
        if (task.high) line("이 항목은 안전 안내를 글로 볼 수 있어요.");
        action("다른 일 고르기", R.drawable.ic_back, false, () -> go("home"));
    }

    private boolean hasFixture(String id) {
        for (String[] fixture : FIXTURES) if (id.equals(fixture[2])) return true;
        return false;
    }

    private void writtenPage() {
        TaskHelp help = task == null ? null : TaskHelp.find(task.id);
        if (help == null) { homePage(); return; }
        heading(task.name);
        line("휴대폰에 따라 메뉴 이름이나 위치가 조금씩 달라요.");
        for (int i = 0; i < help.steps.length; i++) {
            note((i + 1) + "번째", help.steps[i], WHITE, ACCENT);
        }
        action("뒤로", R.drawable.ic_back, false, () -> go("task"));
    }

    private void customTask() {
        EditText input = new EditText(this);
        ui.textSize(input, 17);
        input.setSingleLine();
        input.setHint("예 계산기 열기");
        input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(45)});
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("하려는 일 적기")
                .setMessage("이름과 전화번호는 빼고 적어 주세요.").setView(input)
                .setNegativeButton("닫기", null).setPositiveButton("시작", null).create();
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String value = input.getText().toString().trim();
            if (!value.matches("[가-힣A-Za-z][가-힣A-Za-z ]{1,44}")) {
                input.setError("하려는 일을 글자로 적어 주세요.");
                return;
            }
            dialog.dismiss();
            startTask(new Task("CUSTOM", value, false));
        }));
        dialog.show();
    }

    private String aiTitle() {
        switch (aiState()) {
            case "ready": return "AI 준비 완료";
            case "checking": return "AI 시험 중";
            case "missing": return "AI 키 넣기";
            case "failed": return "AI 다시 확인";
            default: return "AI 시험 필요";
        }
    }

    private void connectionPage() {
        heading("컴퓨터 연결");
        if (!busy.isEmpty()) { busyBox(busy); return; }
        if (connected) {
            note("컴퓨터에 연결됐어요", "컴퓨터 창에서도 연결을 확인할 수 있어요.", SOFT, ACCENT);
            note(practice() ? "연습 중" : aiTitle(), "AI 설정은 컴퓨터 창에서 할 수 있어요.", WHITE, INK);
            action("이대로 도움받기", R.drawable.ic_home, true, () -> go("home"));
        } else {
            note("컴퓨터 연결 확인", "두 기기를 같은 와이파이에 연결해 주세요.", SOFT, ACCENT);
            line("컴퓨터 창에 나온 QR을 앱으로 찍어 주세요.");
        }
        action(connected ? "새 QR로 연결" : "QR 찍기", R.drawable.ic_qr, !connected,
                () -> startActivityForResult(new Intent(this, ScanActivity.class), SCAN));
        action("연결 글 붙여넣기", R.drawable.ic_clipboard, false, this::pastePairing);
        if (link != null) action("연결 다시 확인", R.drawable.ic_refresh, false, this::checkConnection);
        JSONObject diagnostic = health == null ? null : health.optJSONObject("diagnostic");
        if (diagnostic != null) note(diagnostic.optString("message"), "", ROSE, RED);
        if (issue != null || diagnostic != null)
            action("문제 내용 보기", R.drawable.ic_info, false, () -> diagnostics(issue == null ? diagnostic : null));
        if (link != null) action("이 휴대폰에서 연결 지우기", R.drawable.ic_unlink, false, this::forgetLink);
    }

    private void pastePairing() {
        EditText input = new EditText(this);
        ui.textSize(input, 17);
        input.setHint("연결 글");
        input.setSingleLine();
        input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(190)});
        new AlertDialog.Builder(this).setTitle("연결 글 붙여넣기")
                .setMessage("컴퓨터 창에서 ‘연결 글 복사’를 눌러 주세요.")
                .setView(input).setPositiveButton("연결", (d, w) -> pair(input.getText().toString()))
                .setNegativeButton("닫기", null).show();
    }

    private void forgetLink() {
        new AlertDialog.Builder(this).setTitle("이 휴대폰의 연결을 지울까요?")
                .setMessage("다시 쓰려면 컴퓨터의 QR을 찍어 주세요.").setNegativeButton("닫기", null)
                .setPositiveButton("연결 지우기", (dialog, which) -> {
                    cancel();
                    PairingVault.clear(this);
                    link = null;
                    linkVersion++;
                    connected = false;
                    health = null;
                    session = "";
                    issue = null;
                    resetPhoto();
                    message = "";
                    render();
                }).show();
    }

    private void pair(String text) {
        final Link candidate;
        try { candidate = Link.read(text); }
        catch (IllegalArgumentException e) { message = "컴퓨터 창의 QR이나 연결 글을 다시 확인해 주세요."; render(); return; }
        run("연결 정보를 읽었어요. 컴퓨터를 확인 중이에요.", job -> {
            JSONObject value = LanApi.call(job, candidate, "/api/pair",
                    LanApi.fields("secret", candidate.credential, "device_id", deviceId), false);
            Link saved = candidate.withToken(value.getString("token"));
            JSONObject status = LanApi.call(job, saved, "/api/health", null, true);
            if (!validHealth(status)) throw new LanApi.Failure("laptop_reply",
                    "앱과 컴퓨터의 버전을 확인해 주세요.", "laptop_reply", true);
            return new PairResult(saved, status);
        }, paired -> {
            link = paired.link;
            linkVersion++;
            try { PairingVault.save(this, link.packed()); }
            catch (Exception exc) { message = "연결됐어요. 다음에 열 때는 QR을 다시 찍어 주세요."; }
            applyHealth(paired.health);
            fetchTasks(paired.link);
            issue = null;
            render();
            toast("컴퓨터에 연결됐어요.");
        }, false);
    }

    private static final class PairResult {
        final Link link;
        final JSONObject health;
        PairResult(Link link, JSONObject health) { this.link = link; this.health = health; }
    }

    private void checkConnection() {
        Link current = link;
        if (current == null) return;
        run("컴퓨터 확인 중", job -> LanApi.call(job, current, "/api/health", null, true),
                value -> {
                    applyHealth(value);
                    if (connected) fetchTasks(current);
                    render();
                }, true);
    }

    private void fetchTasks(Link current) {
        int version = linkVersion;
        monitorWork.execute(() -> {
            try {
                JSONArray items = LanApi.call(new LanTransport(), current, "/api/tasks", null, true).getJSONArray("tasks");
                List<Task> found = new ArrayList<>();
                for (int i = 0; i < items.length(); i++) {
                    JSONObject value = items.getJSONObject(i);
                    found.add(new Task(value.getString("id"), value.getString("name"), "high".equals(value.getString("risk"))));
                }
                main.post(() -> {
                    if (version != linkVersion || isDestroyed() || found.isEmpty()) return;
                    tasks.clear();
                    tasks.addAll(found);
                    if ("home".equals(page) && operation == null) render();
                });
            } catch (Exception ignored) { /* The built-in list covers the shipped tasks. */ }
        });
    }

    private static boolean validHealth(JSONObject value) {
        return value.optInt("protocol") == 4 && "ready".equals(value.optString("laptop"))
                && !value.optString("session").isEmpty();
    }

    private boolean applyHealth(JSONObject value) {
        String next = value.optString("session");
        if (!validHealth(value)) {
            connected = false;
            message = "앱과 컴퓨터의 버전을 확인해 주세요.";
            return true;
        }
        boolean changed = !session.isEmpty() && !session.equals(next);
        boolean updates = changed || !connected || health == null || !value.toString().equals(health.toString());
        session = next;
        health = value;
        if (!connected && issue != null && issue.linkFailure) { issue = null; message = ""; }
        connected = true;
        if (changed && task != null) {
            stopVoice();
            resetPhoto();
            if (Arrays.asList("photo", "guide", "stop", "done").contains(page)) {
                page = "photo";
                message = "컴퓨터 상태가 바뀌었어요. 사진을 다시 골라 주세요.";
            }
        }
        return updates;
    }

    private final Runnable monitor = new Runnable() {
        @Override public void run() {
            if (!foreground || isDestroyed()) return;
            if (!polling && operation == null && link != null) {
                polling = true;
                int version = linkVersion;
                long generation = requestGeneration;
                Link current = link;
                monitorWork.execute(() -> {
                    try {
                        JSONObject value = LanApi.call(new LanTransport(), current, "/api/health", null, true);
                        main.post(() -> {
                            polling = false;
                            if (version != linkVersion || generation != requestGeneration
                                    || operation != null || isDestroyed()) return;
                            if (applyHealth(value) && !waitingPicker) render();
                        });
                    } catch (LanApi.Failure exc) {
                        main.post(() -> {
                            polling = false;
                            if (version != linkVersion || generation != requestGeneration
                                    || operation != null || isDestroyed()) return;
                            if (exc.linkFailure && connected) {
                                connected = false;
                                issue = exc;
                                if (!waitingPicker) render();
                            } else if (exc.linkFailure && issue == null) {
                                issue = exc;
                                if ("connection".equals(page) && !waitingPicker) render();
                            }
                        });
                    }
                });
            }
            main.postDelayed(this, 6500);
        }
    };

    private void photoPage() {
        if (task == null) { homePage(); return; }
        heading(task.name);
        if (practice()) line("연습 · 준비된 사진으로 한 걸음씩 해 봐요.");
        if (!busy.isEmpty()) { busyBox(busy); return; }
        if (!connected) { action("컴퓨터 연결 확인", R.drawable.ic_laptop, true, () -> go("connection")); return; }
        if (!practice() && !aiReady() && !task.high) {
            line("컴퓨터에서 AI 시험을 해 주세요.");
            action("연결 상태 보기", R.drawable.ic_info, true, () -> go("connection"));
            return;
        }
        if (photo == null) {
            if (practice()) {
                action("연습 사진 고르기", R.drawable.ic_photo, true, () -> chooseFixture(task.id));
            } else if (task.high) {
                line("돈, 내 정보, 수상한 문자는 가까운 사람과 함께 확인해 주세요.");
                action("안내 확인", R.drawable.ic_check, true, this::sendPhoto);
            } else {
                line("휴대폰에서 찍어 둔 화면 사진을 골라 주세요.");
                action("사진 고르기", R.drawable.ic_photo, true, this::pickPhoto);
            }
            return;
        }
        ImageView image = new ImageView(this);
        image.setImageBitmap(photo.preview);
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setContentDescription("고른 사진");
        content.addView(image, new LinearLayout.LayoutParams(-1, ui.dp(265)));
        ui.gap(content, 12);
        if (!practice()) {
            line("사진은 컴퓨터를 거쳐 Google AI로 가요. 내 정보가 보이면 사진을 먼저 고쳐 주세요.");
            Spinner spinner = ui.spinner(CONTEXT_LABELS, Arrays.asList(CONTEXTS).indexOf(context));
            content.addView(spinner);
            spinner.setContentDescription("사진에 보이는 화면 종류");
            spinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
                @Override public void onItemSelected(AdapterView<?> parent, View view, int index, long id) {
                    context = CONTEXTS[index];
                }
                @Override public void onNothingSelected(AdapterView<?> parent) {}
            });
            CheckBox check = new CheckBox(this);
            check.setText("사진 속 이름, 전화번호, 비밀번호를 확인했어요.");
            ui.textSize(check, 16);
            check.setMinHeight(ui.height(54));
            check.setChecked(privacy);
            check.setOnCheckedChangeListener((button, checked) -> privacy = checked);
            content.addView(check);
        }
        action(practice() ? "연습 안내 보기" : "사진 보내기",
                practice() ? R.drawable.ic_play : R.drawable.ic_send, true, this::sendPhoto);
        action("다른 사진 고르기", R.drawable.ic_photo, false, practice() ? () -> chooseFixture(task.id) : this::pickPhoto);
    }

    private void pickPhoto() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("image/*");
        waitingPicker = true;
        try { startActivityForResult(intent, PHOTO); }
        catch (Exception exc) { waitingPicker = false; message = "사진 앱을 열기 어려워요."; render(); }
    }

    private void chooseFixture(String filter) {
        final String fixtureSession = session;
        List<String[]> options = new ArrayList<>();
        for (String[] entry : FIXTURES) if (filter == null || filter.equals(entry[2])) options.add(entry);
        if (options.isEmpty()) { toast("연습은 카톡 사진 보내기, 글씨 키우기, 앱 깔기에서 해 보세요."); return; }
        new AlertDialog.Builder(this).setTitle("연습 사진 고르기")
                .setAdapter(ui.choices(options.stream().map(entry -> entry[1]).toArray(String[]::new), false), (dialog, index) -> {
                    if (!connected || !practice() || !fixtureSession.equals(session)) {
                        toast("컴퓨터 상태가 바뀌었어요. 사진을 다시 골라 주세요.");
                        return;
                    }
                    String[] selected = options.get(index);
                    if (task == null || !task.id.equals(selected[2]) || !"photo".equals(page)) {
                        startTask(findTask(selected[2]));
                        page = "photo";
                    }
                    resetPhoto();
                    scroll.scrollTo(0, 0);
                    run("연습 사진 여는 중", job -> Photo.practice(this, selected[0]), value -> {
                        photo = value;
                        render();
                    }, false);
                }).setNegativeButton("닫기", null).show();
    }

    private void sendPhoto() {
        if (!connected || link == null || task == null) { go("connection"); return; }
        final boolean rehearsal = practice();
        boolean skip = task.high && !rehearsal;
        if (!skip && photo == null) return;
        if (!skip && rehearsal != (photo.fixture != null)) {
            resetPhoto();
            message = "컴퓨터 상태가 바뀌었어요. 사진을 다시 골라 주세요.";
            render();
            return;
        }
        if (!skip && !rehearsal && !privacy) {
            message = "사진을 보고 내 정보가 가려졌는지 확인해 주세요.";
            render();
            return;
        }
        final Link current = link;
        final Task selected = task;
        final Photo chosen = photo;
        final String known = session, screen = context;
        run(skip ? "안내 확인 중" : "사진 보는 중", job -> {
            JSONObject status = LanApi.call(job, current, "/api/health", null, true);
            if (!known.equals(status.optString("session"))) throw new LanApi.Failure("session_changed",
                    "컴퓨터 상태가 바뀌었어요. 사진을 다시 골라 주세요.", "session_changed", false);
            JSONObject data = LanApi.fields("task_id", selected.id, "context", screen, "privacy_checked", true,
                    "session", known, "request_id", UUID.randomUUID().toString().replace("-", ""));
            if (!skip) {
                data.put("photo", Base64.encodeToString(chosen.bytes, Base64.NO_WRAP));
                if (rehearsal) data.put("fixture", chosen.fixture);
            }
            if ("CUSTOM".equals(selected.id)) data.put("custom_task", selected.name);
            return LanApi.call(job, current, "/api/guide", data, true);
        }, value -> {
            if (!known.equals(value.optString("session")) || !known.equals(session)) {
                resetPhoto();
                message = "컴퓨터 상태가 바뀌었어요. 사진을 다시 골라 주세요.";
                render();
                return;
            }
            try { journal.add(value.getJSONObject("record")); }
            catch (Exception ex) { message = "이 휴대폰의 저장 공간을 확인해 주세요."; }
            resultPreview = skip || chosen == null ? null : chosen.preview;
            photo = null;
            privacy = false;
            targetConfirmed = false;
            result = value;
            String outcome = result.optString("outcome");
            page = "guide".equals(outcome) ? "guide" : "done".equals(outcome) ? "done" : "stop";
            render();
            scroll.scrollTo(0, 0);
        }, true);
    }

    private void guidePage() {
        if (result == null) { photoPage(); return; }
        boolean sample = "mock_test".equals(result.optString("data_source")) || practice();
        heading((sample ? "연습 · " : "AI 안내 · ") + step + "번째");
        String target = result.optString("target");
        if (!targetConfirmed) {
            String location = result.optString("location");
            String place = location.isEmpty() ? "사진에서" : location + "에서";
            boolean icon = "icon".equals(result.optString("target_kind"));
            boolean checkRecipient = result.optBoolean("check_recipient");
            String findTarget = place + " ‘" + target + "’ " + (icon ? "버튼을" : "글자를") + " 찾아 주세요.";
            if (checkRecipient) findTarget += "\n받는 사람과 사진이 맞는지 카톡에서 확인해 주세요.";
            showResultPhoto("누를 곳 찾기", findTarget, "이곳을 고른 이유", SOFT, ACCENT);
            action(checkRecipient ? "받는 사람과 사진이 맞아요" : "사진에 보여요", R.drawable.ic_check, true, () -> {
                targetConfirmed = true;
                render();
                scroll.scrollTo(0, 0);
            });
            action("다른 사진 고르기", R.drawable.ic_photo, false, () -> nextPhoto(false));
            return;
        }
        showResultPhoto("지금 할 일", approvedInstruction(), "이곳을 고른 이유", SOFT, ACCENT);
        if (!busy.isEmpty()) { busyBox(busy); return; }
        if (!voiceMessage.isEmpty()) line(voiceMessage);
        action(voice.active() ? "읽기 멈추기" : "소리로 듣기", R.drawable.ic_sound, false, this::speak);
        if (offerVoiceSetup)
            action("음성 설정 열기", R.drawable.ic_info, false, voice::openSettings);
        action("다음 사진 고르기", R.drawable.ic_photo, true, () -> nextPhoto(true));
        action("여기서 끝내기", R.drawable.ic_stop, false, () -> go("home"));
    }

    private void stopPage() {
        heading(practice() ? "연습 · 잠깐 멈춰요" : "잠깐 멈춰요");
        String detail = result == null ? "" : result.optString("message");
        String reason = result == null ? "" : result.optString("reason_code");
        boolean risk = reason.startsWith("risky_") || reason.equals("gate_stop");
        showResultPhoto("지금 할 일", detail, "이렇게 안내한 이유", ROSE, RED);
        boolean hasWritten = task != null && TaskHelp.find(task.id) != null;
        if (hasWritten && (!risk || task.high || reason.equals("gate_stop")))
            action("글로 순서 보기", R.drawable.ic_document, !reason.equals("choose_photo"), () -> go("written"));
        if (!risk) action(reason.equals("choose_photo") ? "사진 고른 다음 화면 보내기" : "사진 다시 고르기", R.drawable.ic_photo, !hasWritten || reason.equals("choose_photo"), () -> nextPhoto(false));
        action("처음으로", R.drawable.ic_home, false, () -> go("home"));
    }

    private void donePage() {
        heading(practice() ? "연습 끝" : "화면 확인");
        showResultPhoto("확인할 내용", result == null ? "" : result.optString("message"),
                "이렇게 안내한 이유", SOFT, ACCENT);
        action("처음으로", R.drawable.ic_home, true, () -> go("home"));
        action("사진 다시 고르기", R.drawable.ic_photo, false, () -> nextPhoto(false));
    }

    private void showResultPhoto(String title, String instruction, String reasonTitle, int color, int ink) {
        LinearLayout card = ui.card(color);
        card.addView(ui.text(title, 16, ink, true));
        ui.gap(card, 5);
        card.addView(ui.text(instruction, 21, INK, true));
        String explanation = reasonTitle.isEmpty() || result == null ? "" : result.optString("explanation");
        if (result != null && !reasonTitle.isEmpty()) {
            if ("mock_test".equals(result.optString("data_source"))) {
                reasonTitle = "연습용 설명";
                if (explanation.isEmpty()) explanation = "연습 사진에 맞춰 미리 준비한 결과예요.";
            } else {
                switch (result.optString("explanation_source")) {
                    case "model_generated": reasonTitle = "AI가 판단한 이유"; break;
                    case "model_evidence": reasonTitle = "AI가 찾은 화면 단서"; break;
                    case "rule": reasonTitle = "안전 안내"; break;
                    default:
                        reasonTitle = "컴퓨터 프로그램 확인";
                        explanation = "AI가 쓴 이유를 보려면 컴퓨터에서도 한 걸음 0.5.0을 열어 주세요.";
                        break;
                }
            }
        }
        addExplanation(card, reasonTitle, explanation, ink);
        Bitmap frame = resultPreview;
        if (frame != null) {
            ui.gap(card, 8);
            ImageView preview = resultImage(frame);
            preview.setContentDescription("올린 사진. 누르면 크게 보여요.");
            int height = Math.min(250, Math.max(150, getResources().getConfiguration().screenHeightDp / 3));
            card.addView(preview, new LinearLayout.LayoutParams(-1, ui.dp(height)));
            final String photoReasonTitle = reasonTitle, photoExplanation = explanation;
            preview.setOnClickListener(view -> enlargeResult(frame, instruction, photoReasonTitle, photoExplanation, ink));
            TextView zoom = ui.text("사진을 누르면 크게 볼 수 있어요.", 14, ink, false);
            card.addView(zoom);
        }
        content.addView(card);
        ui.gap(content, 12);
    }

    private void addExplanation(LinearLayout parent, String title, String explanation, int ink) {
        if (explanation.isEmpty()) return;
        ui.gap(parent, 12);
        parent.addView(ui.text(title, 16, ink, true));
        ui.gap(parent, 3);
        parent.addView(ui.text(explanation, 17, INK, false));
    }

    private ImageView resultImage(Bitmap frame) {
        ImageView image = new ImageView(this);
        image.setImageBitmap(frame);
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        return image;
    }

    private void enlargeResult(Bitmap frame, String instruction, String reasonTitle, String explanation, int ink) {
        LinearLayout panel = ui.column();
        panel.setPadding(ui.dp(18), ui.dp(3), ui.dp(18), 0);
        panel.addView(ui.text(instruction, 18, INK, true));
        addExplanation(panel, reasonTitle, explanation, ink);
        ImageView enlarged = resultImage(frame);
        enlarged.setContentDescription("올린 사진 크게 보기");
        int height = Math.max(100, getResources().getConfiguration().screenHeightDp / 2);
        panel.addView(enlarged, new LinearLayout.LayoutParams(-1, ui.dp(height)));
        ScrollView box = new ScrollView(this);
        box.addView(panel);
        new AlertDialog.Builder(this).setTitle("올린 사진").setView(box)
                .setPositiveButton("닫기", null).show();
    }

    private void nextPhoto(boolean advance) {
        cancel();
        if (advance) step++;
        resetPhoto();
        message = "";
        page = "photo";
        render();
        scroll.scrollTo(0, 0);
    }

    private String approvedInstruction() {
        if (result == null || !"guide".equals(result.optString("outcome"))) return "";
        String text = result.optString("guide_text");
        if (!text.isEmpty()) return text;
        String target = result.optString("target"), action = result.optString("instruction");
        return target.isEmpty() || action.isEmpty() ? "" : "‘" + target + "’ 항목을 " + action;
    }

    private void speak() {
        if (!foreground || !"guide".equals(page) || !targetConfirmed) return;
        if (voice.active()) {
            stopVoice();
            render();
        } else {
            voice.read(approvedInstruction());
        }
    }

    private void stopVoice() {
        if (voice != null) voice.stop();
        voiceMessage = "";
        offerVoiceSetup = false;
    }

    private Task findTask(String id) {
        for (Task known : tasks) if (known.id.equals(id)) return known;
        return new Task(id, "CUSTOM".equals(id) ? "직접 적은 일" : "해 본 일", false);
    }

    private void historyPage() {
        heading("사용 기록");
        if (!busy.isEmpty()) { busyBox(busy); return; }
        Spinner filter = ui.spinner(HISTORY_LABELS, historyIndex);
        content.addView(filter);
        ui.gap(content, 10);
        LinearLayout rows = ui.column();
        content.addView(rows);
        filter.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> parent, View view, int index, long id) {
                historyIndex = index;
                renderRows(rows);
            }
            @Override public void onNothingSelected(AdapterView<?> parent) {}
        });
        renderRows(rows);
        action("함께 해 본 일 적기", R.drawable.ic_edit, true, () -> FamilyForm.open(this, ui, tasks, row -> {
            journal.add(row);
            historyIndex = "user_test".equals(row.optString("data_source")) ? 2 : 0;
            render();
        }));
        action("함께 해 본 기록 보내기", R.drawable.ic_send, false, this::sendRecords);
        action("기록 파일로 받기", R.drawable.ic_download, false, this::exportRecords);
    }

    private void renderRows(LinearLayout rows) {
        rows.removeAllViews();
        try {
            JSONArray entries = journal.rows(SOURCES[historyIndex]);
            if (entries.length() == 0) rows.addView(ui.text("여기에 쌓인 기록이 비어 있어요.", 16, MUTED, false));
            for (int i = entries.length() - 1; i >= Math.max(0, entries.length() - 30); i--) {
                JSONObject value = entries.optJSONObject(i);
                if (value == null) continue;
                LinearLayout card = ui.card(WHITE);
                card.addView(ui.text(findTask(value.optString("task_id")).name, 18, INK, true));
                String when = value.optString("saved_at");
                if (when.length() >= 10) when = when.substring(0, 10);
                card.addView(ui.text(outcomeLabel(value.optString("outcome")) + "  " + when, 14, MUTED, false));
                if ("family".equals(value.optString("kind"))) {
                    card.addView(ui.text(value.optBoolean("sent") ? "컴퓨터에 보냄" : "휴대폰에 저장", 14, ACCENT, false));
                }
                rows.addView(card);
                ui.gap(rows, 7);
            }
        } catch (Exception exc) { rows.addView(ui.text("기록을 열기 어려워요.", 16, RED, false)); }
        ui.gap(rows, 10);
    }

    private String outcomeLabel(String value) {
        switch (value) {
            case "guide": return "안내";
            case "stop": case "stopped": return "중간에 멈춤";
            case "done": return "화면 확인";
            case "independent": case "혼자 성공": return "혼자 끝냄";
            case "with_help": case "도움받아 성공": return "도움받아 끝냄";
            case "error": return "다시 확인";
            default: return "저장한 기록";
        }
    }

    private void sendRecords() {
        Link current = link;
        if (current == null || !connected) { toast("컴퓨터에 연결해 주세요."); return; }
        run("기록 보내는 중", job -> {
            int sent = 0;
            for (JSONObject record : journal.pending()) {
                LanApi.call(job, current, "/api/record", record, true);
                journal.markSent(record.getString("data_source"), record.getString("id"));
                sent++;
            }
            return sent;
        }, count -> { toast(count + "개 기록을 보냈어요."); render(); }, true);
    }

    private void exportRecords() {
        recordsLegacyExport = historyIndex == 4;
        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("application/json").putExtra(Intent.EXTRA_TITLE,
                        recordsLegacyExport ? "hangeoreum-legacy.json" : "hangeoreum-records.json");
        try { startActivityForResult(intent, EXPORT); }
        catch (Exception ex) { toast("파일 저장 화면을 열기 어려워요."); }
    }

    private void diagnostics(JSONObject diagnostic) {
        String value = diagnostic != null ? diagnostic.toString() : issue == null ? "" : issue.diagnostic;
        String code = diagnostic != null ? diagnostic.optString("code") : issue == null ? "" : issue.code;
        new AlertDialog.Builder(this).setTitle("문제 내용").setMessage("문제 번호 " + code)
                .setNegativeButton("닫기", null).setPositiveButton("복사", (d, w) -> {
                    ClipboardManager clipboard = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
                    clipboard.setPrimaryClip(ClipData.newPlainText("한 걸음 문제 내용", value));
                    toast("문제 내용을 복사했어요.");
                }).show();
    }

    private interface Worker<T> { T perform(LanTransport job) throws Exception; }
    private interface Complete<T> { void accept(T result); }

    private <T> void run(String label, Worker<T> action, Complete<T> done, boolean affectsLink) {
        cancel();
        requestGeneration++;
        message = "";
        busy = label;
        issue = null;
        LanTransport job = new LanTransport();
        operation = job;
        render();
        work.execute(() -> {
            try {
                T value = action.perform(job);
                main.post(() -> {
                    if (!finish(job)) return;
                    done.accept(value);
                });
            } catch (Exception exc) {
                main.post(() -> {
                    if (!finish(job)) return;
                    if (exc instanceof LanApi.Failure) {
                        issue = (LanApi.Failure) exc;
                        if (affectsLink && issue.linkFailure) connected = false;
                        if ("session_changed".equals(issue.code)) resetPhoto();
                        message = issue.getMessage();
                    } else {
                        message = "파일을 열거나 저장하기 어려워요. 저장 공간과 사진을 확인해 주세요.";
                    }
                    render();
                });
            }
        });
    }

    private boolean finish(LanTransport job) {
        if (operation != job || isDestroyed()) return false;
        operation = null;
        busy = "";
        return true;
    }

    private void cancel() {
        if (operation != null) operation.cancel();
        operation = null;
        busy = "";
        stopVoice();
    }

    private void toast(String message) { Toast.makeText(this, message, Toast.LENGTH_SHORT).show(); }

    @Override protected void onActivityResult(int request, int code, Intent data) {
        super.onActivityResult(request, code, data);
        if (request == PHOTO) {
            boolean expected = waitingPicker;
            waitingPicker = false;
            if (!"photo".equals(page)) return;
            if (!expected) {
                render();
                return;
            }
            if (code == RESULT_OK && data != null && data.getData() != null) {
                Uri uri = data.getData();
                resetPhoto();
                run("사진 여는 중", job -> Photo.selected(this, uri), value -> { photo = value; render(); }, false);
            } else {
                render();
            }
        } else if (code == RESULT_OK && data != null) {
            if (request == SCAN && data.hasExtra("link")) {
                pair(data.getStringExtra("link"));
            } else if (request == EXPORT && data.getData() != null) {
                boolean existing = recordsLegacyExport;
                Uri uri = data.getData();
                run("기록 파일 만드는 중", job -> {
                    byte[] value = journal.export(existing).getBytes(StandardCharsets.UTF_8);
                    try (OutputStream out = getContentResolver().openOutputStream(uri, "wt")) {
                        if (out == null) throw new java.io.IOException("Export");
                        out.write(value);
                    }
                    return true;
                }, ok -> { toast("기록 파일을 저장했어요."); render(); }, false);
            }
        }
    }

    @Override public void onBackPressed() {
        if ("home".equals(page)) super.onBackPressed();
        else if (task != null && TaskHelp.find(task.id) != null
                && ("written".equals(page) || "photo".equals(page))) go("task");
        else go("home");
    }
}
