package kr.ac.daegu.hangeoreum;

import android.animation.ValueAnimator;
import android.app.Activity;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.graphics.Insets;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.os.Build;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.animation.DecelerateInterpolator;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;

final class Ui {
    static final int BG = 0xfffaf8f2, INK = 0xff24382e, ACCENT = 0xff2d624b,
            MUTED = 0xff54685c, PRIMARY = 0xfff5ce57, SOFT = 0xffeaf0e7,
            RED = 0xff883921, ROSE = 0xfffbeee6, WHITE = 0xfffffefa,
            DIVIDER = 0xffe1e7df;
    private static final float[] TEXT_SCALES = {1f, 1.15f, 1.30f};
    private static final float[] HEIGHT_SCALES = {1f, 1.12f, 1.25f};
    private final Activity activity;
    private final SharedPreferences display;
    private int sizeLevel;

    Ui(Activity activity) {
        this.activity = activity;
        display = activity.getSharedPreferences("display", Activity.MODE_PRIVATE);
        sizeLevel = Math.max(1, Math.min(TEXT_SCALES.length, display.getInt("size_level", 1)));
    }

    int sizeLevel() { return sizeLevel; }

    void setSizeLevel(int level) {
        if (level < 1 || level > TEXT_SCALES.length || level == sizeLevel) return;
        sizeLevel = level;
        display.edit().putInt("size_level", sizeLevel).apply();
    }

    int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }
    int height(int value) { return dp(Math.round(value * HEIGHT_SCALES[sizeLevel - 1])); }
    void textSize(TextView view, float sp) { view.setTextSize(sp * TEXT_SCALES[sizeLevel - 1]); }

    ArrayAdapter<String> choices(String[] options, boolean checkable) {
        int layout = checkable ? android.R.layout.simple_list_item_single_choice : android.R.layout.simple_list_item_1;
        return new ArrayAdapter<String>(activity, layout, options) {
            @Override public View getView(int position, View old, android.view.ViewGroup parent) {
                TextView view = (TextView) super.getView(position, old, parent);
                textSize(view, 17);
                view.setMinHeight(height(50));
                return view;
            }
        };
    }

    static void insets(Activity activity, View root) {
        if (Build.VERSION.SDK_INT >= 30) activity.getWindow().setDecorFitsSystemWindows(false);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime()
                        | WindowInsets.Type.displayCutout());
                v.setPadding(i.left, i.top, i.right, i.bottom);
            } else {
                v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                        insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            }
            return WindowInsets.CONSUMED;
        });
    }

    LinearLayout column() {
        LinearLayout item = new LinearLayout(activity);
        item.setOrientation(LinearLayout.VERTICAL);
        return item;
    }

    LinearLayout row() {
        LinearLayout item = new LinearLayout(activity);
        item.setGravity(Gravity.CENTER_VERTICAL);
        return item;
    }

    /**
     * 0.6.10: Android may end a line between any two Korean syllables, so a sentence came out
     * as "그 화면" / "을 다시 찍어". A word joiner (U+2060, drawn as nothing) between the
     * characters of each word leaves the spaces as the only places to break. A word wider
     * than the line is still broken by the system. Speech uses the original sentence.
     */
    static String keepWords(String value) {
        if (value == null || value.indexOf(' ') < 0) return value;
        StringBuilder out = new StringBuilder(value.length() * 2);
        int previous = -1;
        for (int i = 0; i < value.length(); ) {
            int point = value.codePointAt(i);
            if (previous != -1 && !Character.isWhitespace(previous) && !Character.isWhitespace(point))
                out.append((char) 0x2060);
            out.appendCodePoint(point);
            previous = point;
            i += Character.charCount(point);
        }
        return out.toString();
    }

    TextView text(String value, int size, int color, boolean bold) {
        TextView item = new TextView(activity);
        item.setText(keepWords(value));
        textSize(item, size);
        item.setTextColor(color);
        item.setLineSpacing(height(3), 1);
        if (bold) item.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return item;
    }

    void gap(LinearLayout parent, int size) {
        View space = new View(activity);
        parent.addView(space, new LinearLayout.LayoutParams(1, height(size)));
    }

    private GradientDrawable shape(int color, int radius) {
        GradientDrawable background = new GradientDrawable();
        background.setColor(color);
        background.setCornerRadius(dp(radius));
        if (color == WHITE) background.setStroke(dp(1), DIVIDER);
        return background;
    }

    LinearLayout card(int color) {
        LinearLayout node = column();
        node.setPadding(dp(18), height(16), dp(18), height(16));
        node.setBackground(shape(color, 22));
        return node;
    }

    Button button(String label, int icon, int color, int ink, Runnable action) {
        Button node = new Button(activity);
        node.setText(label);
        node.setAllCaps(false);
        textSize(node, 18);
        node.setTextColor(ink);
        node.setMinHeight(height(61));
        node.setMinWidth(0);
        node.setMinimumWidth(0);
        node.setPaddingRelative(dp(16), height(8), dp(13), height(8));
        node.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
        Drawable picture = activity.getDrawable(icon);
        node.setCompoundDrawablesRelativeWithIntrinsicBounds(picture, null, null, null);
        node.setCompoundDrawablePadding(dp(11));
        node.setBackground(ripple(shape(color, 16)));
        node.setStateListAnimator(null);
        node.setLayoutParams(new LinearLayout.LayoutParams(-1, -2));
        node.setOnClickListener(v -> action.run());
        return node;
    }


    private RippleDrawable ripple(Drawable background) {
        return new RippleDrawable(ColorStateList.valueOf(0x1a132d20), background, null);
    }

    private StateListDrawable stateBackground(int active, int idle, int radius) {
        StateListDrawable state = new StateListDrawable();
        state.addState(new int[]{android.R.attr.state_selected}, shape(active, radius));
        state.addState(new int[0], shape(idle, radius));
        return state;
    }

    void connectionBadge(TextView node) {
        node.setPadding(dp(10), height(5), dp(10), height(5));
        node.setMinimumHeight(height(48));
        node.setGravity(Gravity.CENTER);
        node.setBackground(ripple(stateBackground(PRIMARY, ROSE, 14)));
    }

    void enterPage(View page) {
        if (!ValueAnimator.areAnimatorsEnabled()) return;
        page.setTranslationY(dp(8));
        page.animate().translationY(0f).setDuration(160)
                .setInterpolator(new DecelerateInterpolator()).start();
    }

    Button navButton(String label, int icon, Runnable action) {
        Button node = button(label, icon, WHITE, ACCENT, action);
        node.setBackground(new RippleDrawable(ColorStateList.valueOf(0x1a132d20),
                stateBackground(SOFT, WHITE, 15), shape(WHITE, 15)));
        node.setCompoundDrawablesRelativeWithIntrinsicBounds(null, activity.getDrawable(icon), null, null);
        node.setCompoundDrawablePadding(dp(2));
        node.setPadding(dp(2), height(5), dp(2), height(4));
        node.setGravity(Gravity.CENTER);
        textSize(node, 13);
        return node;
    }

    Spinner spinner(String[] values, int selection) {
        Spinner item = new Spinner(activity, Spinner.MODE_DROPDOWN);
        ArrayAdapter<String> adapter = new ArrayAdapter<String>(activity, android.R.layout.simple_spinner_item, values) {
            @Override public View getView(int position, View old, android.view.ViewGroup parent) {
                TextView view = (TextView) super.getView(position, old, parent);
                textSize(view, 17);
                view.setTextColor(INK);
                view.setPadding(dp(12), height(8), dp(12), height(8));
                return view;
            }
            @Override public View getDropDownView(int position, View old, android.view.ViewGroup parent) {
                TextView view = (TextView) super.getDropDownView(position, old, parent);
                textSize(view, 17);
                view.setMinHeight(height(50));
                return view;
            }
        };
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        item.setAdapter(adapter);
        item.setSelection(selection);
        item.setMinimumHeight(height(52));
        item.setBackground(shape(SOFT, 12));
        return item;
    }
}
