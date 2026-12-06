package com.vkcaps.probe;

import android.app.Activity;
import android.app.ActivityManager;
import android.content.pm.ConfigurationInfo;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.BufferedReader;
import java.io.InputStreamReader;

/**
 * vkcaps probe：把设备的能力摆出来。
 *
 * 这一版只读取系统属性，不做渲染。目的是先跑通 APK 的构建与安装链路，
 * 后面把 Vulkan/Box64 接进来时，直接替换探测部分即可。
 */
public class MainActivity extends Activity {

    private TextView output;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(32, 48, 32, 32);

        TextView title = new TextView(this);
        title.setText("vkcaps · 设备能力");
        title.setTextSize(22);
        root.addView(title);

        output = new TextView(this);
        output.setTextSize(14);
        output.setPadding(0, 24, 0, 24);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(output);
        root.addView(scroll, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        Button refresh = new Button(this);
        refresh.setText("重新探测");
        refresh.setOnClickListener(v -> output.setText(probe()));
        root.addView(refresh, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        Button copy = new Button(this);
        copy.setText("复制结果");
        copy.setOnClickListener(v -> {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            cm.setPrimaryClip(ClipData.newPlainText("vkcaps", output.getText()));
        });
        root.addView(copy, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        setContentView(root);
        output.setText(probe());
    }

    private String probe() {
        StringBuilder sb = new StringBuilder();
        sb.append("型号: ").append(Build.MODEL).append("\n");
        sb.append("硬件: ").append(Build.HARDWARE).append("\n");
        sb.append("ABI : ").append(String.join(", ", Build.SUPPORTED_ABIS)).append("\n");
        if (Build.VERSION.SDK_INT >= 31) {
            sb.append("SoC : ").append(Build.SOC_MODEL).append(" / ").append(Build.SOC_MANUFACTURER).append("\n");
        }
        sb.append("Android: ").append(Build.VERSION.RELEASE).append(" (SDK ")
          .append(Build.VERSION.SDK_INT).append(")\n\n");

        ActivityManager am = (ActivityManager) getSystemService(Context.ACTIVITY_SERVICE);
        ConfigurationInfo cfg = am.getDeviceConfigurationInfo();
        sb.append("GLES: ").append(cfg.getGlEsVersion()).append("\n");

        sb.append("vulkan(prop): ").append(getProp("ro.hardware.vulkan")).append("\n");
        sb.append("vulkan 驱动: ").append(getProp("ro.vulkan.driver")).append("\n");
        sb.append("board: ").append(getProp("ro.board.platform")).append("\n");

        sb.append("\n后续版本会在这里显示 Vulkan 扩展、BC 纹理支持与 Box64 状态。");
        return sb.toString();
    }

    private String getProp(String key) {
        try {
            Process p = Runtime.getRuntime().exec(new String[]{"getprop", key});
            BufferedReader r = new BufferedReader(new InputStreamReader(p.getInputStream()));
            String line = r.readLine();
            p.waitFor();
            if (line == null || line.trim().isEmpty()) {
                return "(空)";
            }
            return line.trim();
        } catch (Exception e) {
            return "(读取失败: " + e.getClass().getSimpleName() + ")";
        }
    }
}
