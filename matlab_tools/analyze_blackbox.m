% analyze_blackbox.m — Script MATLAB Online / Desktop doc file CSV 24 cot tu CODE UAV TO PASS
% Cach dung: Mo file nay trong MATLAB, sua duong dan csvFile va bam Run.

clear; clc; close all;

% Chon file flight_log_*.csv vua xuat tu nut "Xuat CSV" trong Hop den
[fname, fpath] = uigetfile('*.csv', 'Chon file Blackbox CSV tu CODE UAV TO PASS');
if isequal(fname, 0)
    disp('Da huy chon file.');
    return;
end

T = readtable(fullfile(fpath, fname));
t = T.time_s;

% Uoc luong so cell pin LiPo (3S/4S/6S) tu dien ap dau tien
v0 = T.voltage_v(1);
if v0 > 20
    cells = 6;
elseif v0 > 13.5
    cells = 4;
else
    cells = 3;
end
v_cell = T.voltage_v ./ cells;

figure('Name', ['CODE UAV TO PASS Blackbox - ' fname], 'Color', 'w', 'Position', [100 100 1050 640]);

subplot(3, 1, 1);
plot(t, T.target_alt_m, '--', 'Color', [0.45 0.50 0.60], 'LineWidth', 1.4); hold on;
plot(t, T.alt_m, '-', 'Color', [0.05 0.65 0.60], 'LineWidth', 2.0);
grid on; ylabel('Do cao (m)');
title('1. Dap ung dieu khien PID do cao (target_alt_m vs alt_m)');
legend('Dat (target_alt)', 'Thuc te (alt_m)', 'Location', 'best');

subplot(3, 1, 2);
plot(t, v_cell, '-', 'Color', [0.10 0.72 0.48], 'LineWidth', 2.0); hold on;
yline(3.50, '--', 'Canh bao 3.50V', 'Color', [0.95 0.65 0.05], 'LineWidth', 1.3);
yline(3.30, '--', 'Cutoff 3.30V', 'Color', [0.90 0.20 0.24], 'LineWidth', 1.3);
grid on; ylabel('V / cell'); ylim([3.0 4.35]);
title(sprintf('2. Sut ap Pin LiPo (%dS) theo thoi gian', cells));

subplot(3, 1, 3);
plot(t, T.current_a, '-', 'Color', [0.95 0.45 0.15], 'LineWidth', 1.8); hold on;
yyaxis right;
plot(t, T.tilt_deg, ':', 'Color', [0.42 0.35 0.85], 'LineWidth', 1.4);
ylabel('Goc nghieng (deg)');
yyaxis left;
grid on; xlabel('Thoi gian (s)'); ylabel('Dong xa (A)');
title('3. Dong xa Pin (A) & Goc nghieng chong gio (deg)');

fprintf('=== TOM TAT HIEU SUAT ===\n');
fprintf('Thoi luong bay : %.1f s (%d mau)\n', max(t) - min(t), height(T));
fprintf('Do cao lon nhat: %.1f m\n', max(T.alt_m));
fprintf('Sai lech Z max : %.2f m\n', max(abs(T.target_alt_m - T.alt_m)));
fprintf('Ap thap nhat   : %.2f V/cell\n', min(v_cell));
fprintf('Dong xa dinh   : %.1f A\n', max(T.current_a));
