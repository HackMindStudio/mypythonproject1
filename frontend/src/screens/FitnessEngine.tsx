import { MaterialCommunityIcons } from "@expo/vector-icons";
import * as Notifications from "expo-notifications";
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

const C = {
  bg: "#0E1116",
  card: "#161B22",
  card2: "#21262D",
  text: "#F0F2F5",
  muted: "#8B949E",
  orange: "#FF6B35",
  border: "#30363D",
  red: "#DA3633",
  green: "#3FB950",
  blue: "#58A6FF",
};

type Split = {
  id: string;
  label: string;
  description: string;
  days_per_week: number;
  muscles_by_day: string[][];
};
type Exercise = {
  exercise_id: string;
  name: string;
  target_muscle: string;
  secondary_muscles: string[];
  difficulty: string;
  equipment: string;
  sets: number;
  reps: string;
  rest_seconds: number;
  instructions: string[];
  common_mistakes: string[];
  safety_notes: string[];
  alternatives: string[];
  progression_note?: string;
};
type Workout = {
  workout_id: string;
  status: "planned" | "in_progress" | "completed";
  split_id: string;
  split_label: string;
  muscles_planned: string[];
  muscles_trained?: string[];
  exercises_planned: Exercise[];
  exercises_completed?: any[];
  target_minutes: number;
  duration_seconds?: number;
  equipment: string;
  volume_note?: string | null;
  created_at?: string;
  completed_at?: string | null;
};
type Recovery = Record<
  string,
  { ready: boolean; hours_remaining: number; last_trained_at: string | null }
>;
type Assessment = {
  assessment_id?: string;
  marker: string;
  pushups_1min?: number | null;
  squats_1min?: number | null;
  plank_seconds?: number | null;
  run_1km_seconds?: number | null;
  weight_kg?: number | null;
  recorded_at?: string;
};

type Props = { token: string; apiBase: string; goBack: () => void };

const EQUIPMENT_OPTIONS: { id: string; label: string }[] = [
  { id: "none", label: "No equipment" },
  { id: "bands", label: "Resistance bands" },
  { id: "dumbbells", label: "Dumbbells" },
  { id: "home_gym", label: "Home gym" },
  { id: "full_gym", label: "Full gym" },
];

const TIME_OPTIONS = [30, 45, 60];

const Icon = ({ name, size = 22, color = C.text }: { name: any; size?: number; color?: string }) => (
  <MaterialCommunityIcons name={name} size={size} color={color} />
);

const errMessage = (e: any): string =>
  (e && (e.message || e.toString())) || "Something went wrong";

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
    shouldShowList: false,
  }),
});

const formatDuration = (secs: number): string => {
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
};

const humanMuscle = (m: string): string =>
  m.replace("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());

// ---------------------------------------------------------------------------
// Root Fitness screen — sub-view state machine
// ---------------------------------------------------------------------------
export default function FitnessEngine({ token, apiBase, goBack }: Props) {
  type View =
    | "hub"
    | "split-picker"
    | "workout-preview"
    | "workout-runner"
    | "workout-complete"
    | "history"
    | "assessment"
    | "progress";
  const [view, setView] = useState<View>("hub");
  const [splits, setSplits] = useState<Split[]>([]);
  const [recovery, setRecovery] = useState<Recovery>({});
  const [history, setHistory] = useState<Workout[]>([]);
  const [assessments, setAssessments] = useState<Assessment[]>([]);
  const [activeWorkout, setActiveWorkout] = useState<Workout | null>(null);
  const [selectedSplit, setSelectedSplit] = useState<string>("full_body");
  const [selectedEquipment, setSelectedEquipment] = useState<string>("none");
  const [selectedMinutes, setSelectedMinutes] = useState<number>(45);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const request = useCallback(
    async (path: string, options: RequestInit = {}) => {
      const r = await fetch(`${apiBase}${path}`, {
        ...options,
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail || `Request failed (${r.status})`);
      return body;
    },
    [apiBase, token]
  );

  const loadEverything = useCallback(async () => {
    setLoading(true);
    try {
      const [catalog, rec, hist, asm] = await Promise.all([
        request("/fitness/catalog"),
        request("/fitness/recovery"),
        request("/fitness/workouts?limit=20"),
        request("/fitness/assessments"),
      ]);
      setSplits(catalog.splits || []);
      setRecovery(rec.recovery || {});
      setHistory(hist.workouts || []);
      setAssessments(asm.assessments || []);
      // Any in-progress workout?
      const running = (hist.workouts || []).find((w: Workout) => w.status === "in_progress");
      if (running) {
        setActiveWorkout(running);
      }
    } catch (e: any) {
      setError(errMessage(e));
    } finally {
      setLoading(false);
    }
  }, [request]);

  useEffect(() => {
    loadEverything();
  }, [loadEverything]);

  const openPicker = () => {
    setError(null);
    setView("split-picker");
  };

  const generateWorkout = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const data = await request("/fitness/workouts/generate", {
        method: "POST",
        body: JSON.stringify({
          split_id: selectedSplit,
          target_minutes: selectedMinutes,
          equipment: selectedEquipment,
        }),
      });
      setActiveWorkout(data.workout);
      setView("workout-preview");
    } catch (e: any) {
      setError(errMessage(e));
    } finally {
      setBusy(false);
    }
  }, [request, selectedEquipment, selectedMinutes, selectedSplit]);

  const startWorkout = useCallback(async () => {
    if (!activeWorkout) return;
    setBusy(true);
    try {
      const data = await request(`/fitness/workouts/${activeWorkout.workout_id}/start`, {
        method: "POST",
      });
      setActiveWorkout(data.workout);
      setView("workout-runner");
    } catch (e: any) {
      setError(errMessage(e));
    } finally {
      setBusy(false);
    }
  }, [activeWorkout, request]);

  const finalizeWorkout = useCallback(
    async (
      payload: {
        exercises_completed: any[];
        soreness_report: Record<string, number>;
        duration_seconds: number;
      }
    ) => {
      if (!activeWorkout) return;
      setBusy(true);
      try {
        const data = await request(
          `/fitness/workouts/${activeWorkout.workout_id}/complete`,
          { method: "POST", body: JSON.stringify(payload) }
        );
        setActiveWorkout(data.workout);
        setView("workout-complete");
        loadEverything();
      } catch (e: any) {
        setError(errMessage(e));
      } finally {
        setBusy(false);
      }
    },
    [activeWorkout, loadEverything, request]
  );

  const submitAssessment = useCallback(
    async (record: Assessment) => {
      setBusy(true);
      try {
        await request("/fitness/assessments", {
          method: "POST",
          body: JSON.stringify(record),
        });
        await loadEverything();
        setView("hub");
      } catch (e: any) {
        setError(errMessage(e));
      } finally {
        setBusy(false);
      }
    },
    [loadEverything, request]
  );

  if (loading) {
    return (
      <View style={styles.loading} testID="fitness-loading">
        <ActivityIndicator color={C.orange} size="large" />
        <Text style={styles.muted}>Loading Fitness Engine…</Text>
      </View>
    );
  }

  const commonProps = {
    goBack: () => setView("hub"),
    error,
    setError,
  };

  switch (view) {
    case "split-picker":
      return (
        <SplitPicker
          {...commonProps}
          splits={splits}
          selectedSplit={selectedSplit}
          setSelectedSplit={setSelectedSplit}
          selectedEquipment={selectedEquipment}
          setSelectedEquipment={setSelectedEquipment}
          selectedMinutes={selectedMinutes}
          setSelectedMinutes={setSelectedMinutes}
          onGenerate={generateWorkout}
          busy={busy}
        />
      );
    case "workout-preview":
      return activeWorkout ? (
        <WorkoutPreview
          {...commonProps}
          workout={activeWorkout}
          onStart={startWorkout}
          busy={busy}
        />
      ) : null;
    case "workout-runner":
      return activeWorkout ? (
        <WorkoutRunner
          {...commonProps}
          workout={activeWorkout}
          onFinish={finalizeWorkout}
          busy={busy}
        />
      ) : null;
    case "workout-complete":
      return activeWorkout ? (
        <WorkoutComplete
          {...commonProps}
          workout={activeWorkout}
          onDone={() => {
            setActiveWorkout(null);
            setView("hub");
          }}
        />
      ) : null;
    case "history":
      return <HistoryScreen {...commonProps} history={history} />;
    case "assessment":
      return (
        <AssessmentScreen
          {...commonProps}
          assessments={assessments}
          onSubmit={submitAssessment}
          busy={busy}
        />
      );
    case "progress":
      return <ProgressScreen {...commonProps} request={request} />;
    default:
      return (
        <FitnessHub
          goBack={goBack}
          recovery={recovery}
          history={history}
          assessments={assessments}
          onStart={openPicker}
          onOpenHistory={() => setView("history")}
          onOpenAssessment={() => setView("assessment")}
          onOpenProgress={() => setView("progress")}
          activeWorkout={activeWorkout}
          onResume={() => setView("workout-runner")}
        />
      );
  }
}

// ---------------------------------------------------------------------------
// Hub
// ---------------------------------------------------------------------------
function FitnessHub({
  goBack,
  recovery,
  history,
  assessments,
  onStart,
  onOpenHistory,
  onOpenAssessment,
  onOpenProgress,
  activeWorkout,
  onResume,
}: {
  goBack: () => void;
  recovery: Recovery;
  history: Workout[];
  assessments: Assessment[];
  onStart: () => void;
  onOpenHistory: () => void;
  onOpenAssessment: () => void;
  onOpenProgress: () => void;
  activeWorkout: Workout | null;
  onResume: () => void;
}) {
  const readyCount = Object.values(recovery).filter((r) => r.ready).length;
  const recoveringCount = Object.values(recovery).length - readyCount;
  const hasBaseline = assessments.some((a) => a.marker === "baseline");
  const completedThisWeek = history.filter((h) => {
    if (h.status !== "completed" || !h.completed_at) return false;
    const t = new Date(h.completed_at).getTime();
    return Date.now() - t < 7 * 24 * 3600 * 1000;
  }).length;

  return (
    <ScrollView
      style={styles.scrollShell}
      contentContainerStyle={styles.scroll}
      testID="fitness-hub"
      showsVerticalScrollIndicator={false}
    >
      <ScreenHeader title="Fitness" subtitle="Train with intent." goBack={goBack} />

      {activeWorkout && activeWorkout.status === "in_progress" ? (
        <Pressable
          style={styles.resumeCard}
          onPress={onResume}
          testID="fitness-resume-card"
        >
          <View style={{ flex: 1 }}>
            <Text style={styles.kicker}>WORKOUT IN PROGRESS</Text>
            <Text style={styles.cardTitle}>Resume {activeWorkout.split_label}</Text>
            <Text style={styles.muted}>
              {activeWorkout.exercises_planned.length} exercises · pick up where you left off
            </Text>
          </View>
          <Icon name="play-circle" size={40} color={C.bg} />
        </Pressable>
      ) : null}

      {!hasBaseline ? (
        <Pressable
          style={styles.baselineCard}
          onPress={onOpenAssessment}
          testID="fitness-baseline-card"
        >
          <Icon name="clipboard-pulse-outline" color={C.orange} size={26} />
          <View style={{ flex: 1 }}>
            <Text style={styles.cardTitle}>Day 1 assessment</Text>
            <Text style={styles.muted}>
              Log your baseline: push-ups, squats, plank, 1&nbsp;km run.
            </Text>
          </View>
          <Icon name="chevron-right" color={C.muted} />
        </Pressable>
      ) : null}

      <View style={styles.statsRow} testID="fitness-week-stats">
        <StatBox label="THIS WEEK" value={String(completedThisWeek)} tint={C.orange} />
        <StatBox label="MUSCLES READY" value={String(readyCount)} tint={C.green} />
        <StatBox label="RECOVERING" value={String(recoveringCount)} tint={C.blue} />
      </View>

      <Pressable
        onPress={onStart}
        style={({ pressed }) => [
          styles.primaryButton,
          pressed && { opacity: 0.85 },
        ]}
        testID="fitness-start-button"
      >
        <Icon name="dumbbell" size={22} color={C.bg} />
        <Text style={styles.primaryButtonText}>Start a workout</Text>
      </Pressable>

      <Text style={styles.sectionTitle}>Muscle recovery</Text>
      <View style={styles.recoveryGrid}>
        {Object.entries(recovery).map(([muscle, r]) => (
          <View
            key={muscle}
            style={[
              styles.recoveryChip,
              !r.ready && { borderColor: C.blue, backgroundColor: "#58A6FF10" },
              r.ready && { borderColor: C.green, backgroundColor: "#3FB95015" },
            ]}
            testID={`fitness-recovery-${muscle}`}
          >
            <Text style={styles.recoveryMuscle}>{humanMuscle(muscle)}</Text>
            <Text
              style={[styles.recoveryTime, { color: r.ready ? C.green : C.blue }]}
            >
              {r.ready ? "Ready" : `${Math.round(r.hours_remaining)}h`}
            </Text>
          </View>
        ))}
      </View>

      <Text style={styles.sectionTitle}>Explore</Text>
      <View style={{ gap: 10 }}>
        <NavRow
          icon="history"
          title="Workout history"
          subtitle={`${history.length} sessions logged`}
          onPress={onOpenHistory}
          testID="fitness-open-history"
        />
        <NavRow
          icon="clipboard-pulse-outline"
          title="Assessments"
          subtitle={`${assessments.length} recorded · baseline, month 1/3/6, year 1`}
          onPress={onOpenAssessment}
          testID="fitness-open-assessment"
        />
        <NavRow
          icon="chart-line"
          title="Progress compare"
          subtitle="Baseline vs latest"
          onPress={onOpenProgress}
          testID="fitness-open-progress"
        />
      </View>
    </ScrollView>
  );
}

// ---------------------------------------------------------------------------
// Split picker
// ---------------------------------------------------------------------------
function SplitPicker({
  goBack,
  splits,
  selectedSplit,
  setSelectedSplit,
  selectedEquipment,
  setSelectedEquipment,
  selectedMinutes,
  setSelectedMinutes,
  onGenerate,
  busy,
  error,
}: any) {
  return (
    <ScrollView style={styles.scrollShell} contentContainerStyle={styles.scroll} testID="fitness-split-picker">
      <ScreenHeader title="Plan today" subtitle="Choose your split and go." goBack={goBack} />

      <Text style={styles.sectionTitle}>Training split</Text>
      <View style={{ gap: 10 }}>
        {splits.map((s: Split) => (
          <Pressable
            key={s.id}
            onPress={() => setSelectedSplit(s.id)}
            style={[
              styles.splitCard,
              selectedSplit === s.id && styles.splitCardActive,
            ]}
            testID={`fitness-split-${s.id}`}
          >
            <View style={{ flex: 1 }}>
              <Text style={styles.splitLabel}>{s.label}</Text>
              <Text style={styles.muted}>{s.description}</Text>
              <Text style={styles.splitMeta}>
                {s.days_per_week} days per week
              </Text>
            </View>
            {selectedSplit === s.id ? (
              <Icon name="check-circle" size={22} color={C.orange} />
            ) : (
              <Icon name="circle-outline" size={22} color={C.muted} />
            )}
          </Pressable>
        ))}
      </View>

      <Text style={styles.sectionTitle}>Equipment</Text>
      <View style={styles.chipRow}>
        {EQUIPMENT_OPTIONS.map((e) => (
          <Pressable
            key={e.id}
            onPress={() => setSelectedEquipment(e.id)}
            style={[
              styles.pillChip,
              selectedEquipment === e.id && styles.pillChipActive,
            ]}
            testID={`fitness-equipment-${e.id}`}
          >
            <Text
              style={[
                styles.pillText,
                selectedEquipment === e.id && { color: C.bg },
              ]}
            >
              {e.label}
            </Text>
          </Pressable>
        ))}
      </View>

      <Text style={styles.sectionTitle}>Time available</Text>
      <View style={styles.chipRow}>
        {TIME_OPTIONS.map((m) => (
          <Pressable
            key={m}
            onPress={() => setSelectedMinutes(m)}
            style={[
              styles.pillChip,
              selectedMinutes === m && styles.pillChipActive,
            ]}
            testID={`fitness-time-${m}`}
          >
            <Text
              style={[
                styles.pillText,
                selectedMinutes === m && { color: C.bg },
              ]}
            >
              {m} min
            </Text>
          </Pressable>
        ))}
      </View>

      {error ? <Text style={styles.errorText}>{error}</Text> : null}

      <Pressable
        onPress={onGenerate}
        disabled={busy}
        style={({ pressed }) => [
          styles.primaryButton,
          (busy || pressed) && { opacity: 0.75 },
          { marginTop: 24 },
        ]}
        testID="fitness-generate-button"
      >
        {busy ? (
          <ActivityIndicator color={C.bg} />
        ) : (
          <>
            <Icon name="magic-staff" size={20} color={C.bg} />
            <Text style={styles.primaryButtonText}>Generate my workout</Text>
          </>
        )}
      </Pressable>
    </ScrollView>
  );
}

// ---------------------------------------------------------------------------
// Workout preview
// ---------------------------------------------------------------------------
function WorkoutPreview({
  goBack,
  workout,
  onStart,
  busy,
}: {
  goBack: () => void;
  workout: Workout;
  onStart: () => void;
  busy: boolean;
}) {
  return (
    <ScrollView style={styles.scrollShell} contentContainerStyle={styles.scroll} testID="fitness-preview">
      <ScreenHeader
        title="Today's plan"
        subtitle={workout.split_label}
        goBack={goBack}
      />
      <View style={styles.previewMetaCard}>
        <View style={{ flex: 1 }}>
          <Text style={styles.kicker}>MUSCLES</Text>
          <Text style={styles.previewMeta}>
            {(workout.muscles_planned || []).map(humanMuscle).join(" · ")}
          </Text>
        </View>
        <View>
          <Text style={styles.kicker}>TIME</Text>
          <Text style={styles.previewMeta}>{workout.target_minutes} min</Text>
        </View>
      </View>
      {workout.volume_note ? (
        <View style={styles.noteBanner}>
          <Icon name="information-outline" size={18} color={C.blue} />
          <Text style={styles.noteText}>{workout.volume_note}</Text>
        </View>
      ) : null}

      {workout.exercises_planned.map((e, idx) => (
        <View
          key={e.exercise_id + idx}
          style={styles.exerciseCard}
          testID={`fitness-preview-exercise-${idx}`}
        >
          <View style={styles.exerciseRow}>
            <View style={styles.exerciseIdx}>
              <Text style={styles.exerciseIdxText}>{idx + 1}</Text>
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.exerciseName}>{e.name}</Text>
              <Text style={styles.muted}>
                {humanMuscle(e.target_muscle)} · {e.difficulty}
              </Text>
              <Text style={styles.exerciseSpec}>
                {e.sets} × {e.reps} · rest {e.rest_seconds}s
              </Text>
              {e.progression_note && e.progression_note !== "starting weight" ? (
                <Text style={styles.progressionHint}>+ {e.progression_note}</Text>
              ) : null}
            </View>
          </View>
        </View>
      ))}

      <Pressable
        onPress={onStart}
        disabled={busy}
        style={({ pressed }) => [
          styles.primaryButton,
          (busy || pressed) && { opacity: 0.85 },
          { marginTop: 20 },
        ]}
        testID="fitness-start-workout-button"
      >
        {busy ? (
          <ActivityIndicator color={C.bg} />
        ) : (
          <>
            <Icon name="play" size={20} color={C.bg} />
            <Text style={styles.primaryButtonText}>Start workout</Text>
          </>
        )}
      </Pressable>
    </ScrollView>
  );
}

// ---------------------------------------------------------------------------
// Workout runner — exercise by exercise + sets/reps + rest timer
// ---------------------------------------------------------------------------
function WorkoutRunner({
  goBack,
  workout,
  onFinish,
  busy,
}: {
  goBack: () => void;
  workout: Workout;
  onFinish: (payload: {
    exercises_completed: any[];
    soreness_report: Record<string, number>;
    duration_seconds: number;
  }) => void;
  busy: boolean;
}) {
  const [idx, setIdx] = useState(0);
  const [logs, setLogs] = useState<
    Record<string, { reps: number[]; skipped: boolean }>
  >(() => {
    const initial: Record<string, { reps: number[]; skipped: boolean }> = {};
    workout.exercises_planned.forEach((e) => {
      initial[e.exercise_id] = { reps: Array(e.sets).fill(0), skipped: false };
    });
    return initial;
  });
  const [timerSecs, setTimerSecs] = useState<number>(0);
  const [timerRunning, setTimerRunning] = useState(false);
  const [notifId, setNotifId] = useState<string | null>(null);
  const [instructionsOpen, setInstructionsOpen] = useState(false);
  const startedAt = useRef(Date.now());

  const current = workout.exercises_planned[idx];
  const exerciseLog = logs[current.exercise_id];

  useEffect(() => {
    (async () => {
      try {
        const perm = await Notifications.getPermissionsAsync();
        if (perm.status !== "granted" && perm.canAskAgain !== false) {
          await Notifications.requestPermissionsAsync();
        }
        if (Platform.OS === "android") {
          await Notifications.setNotificationChannelAsync("rest-timer", {
            name: "Rest timer",
            importance: Notifications.AndroidImportance.HIGH,
          });
        }
      } catch {
        // permissions denied — timer still works in-foreground
      }
    })();
  }, []);

  useEffect(() => {
    if (!timerRunning) return;
    const interval = setInterval(() => {
      setTimerSecs((s) => {
        if (s <= 1) {
          setTimerRunning(false);
          return 0;
        }
        return s - 1;
      });
    }, 1000);
    return () => clearInterval(interval);
  }, [timerRunning]);

  const startRest = useCallback(async () => {
    setTimerSecs(current.rest_seconds);
    setTimerRunning(true);
    // Cancel any prior scheduled notif
    if (notifId) {
      try {
        await Notifications.cancelScheduledNotificationAsync(notifId);
      } catch {}
    }
    try {
      const id = await Notifications.scheduleNotificationAsync({
        content: {
          title: "Rest done — next set 💪",
          body: `${current.name} · set ${
            exerciseLog.reps.filter((r) => r > 0).length + 1
          }`,
        },
        trigger: {
          type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,
          seconds: current.rest_seconds,
        } as any,
      });
      setNotifId(id);
    } catch {
      // fine — in-foreground timer still ticks
    }
  }, [current.name, current.rest_seconds, exerciseLog?.reps, notifId]);

  const stopRest = useCallback(async () => {
    setTimerRunning(false);
    setTimerSecs(0);
    if (notifId) {
      try {
        await Notifications.cancelScheduledNotificationAsync(notifId);
      } catch {}
      setNotifId(null);
    }
  }, [notifId]);

  const logSet = (setIndex: number, reps: number) => {
    setLogs((prev) => ({
      ...prev,
      [current.exercise_id]: {
        ...prev[current.exercise_id],
        reps: prev[current.exercise_id].reps.map((r, i) => (i === setIndex ? reps : r)),
      },
    }));
  };

  const nextExercise = () => {
    stopRest();
    if (idx + 1 < workout.exercises_planned.length) {
      setIdx(idx + 1);
    }
  };
  const prevExercise = () => {
    stopRest();
    if (idx > 0) setIdx(idx - 1);
  };

  const skipExercise = () => {
    setLogs((prev) => ({
      ...prev,
      [current.exercise_id]: { ...prev[current.exercise_id], skipped: true },
    }));
    nextExercise();
  };

  const finish = () => {
    stopRest();
    const exercises_completed = workout.exercises_planned.map((e) => ({
      exercise_id: e.exercise_id,
      skipped: logs[e.exercise_id].skipped,
      sets: logs[e.exercise_id].reps.map((r) => ({ reps: r })),
    }));
    const duration_seconds = Math.round((Date.now() - startedAt.current) / 1000);
    onFinish({ exercises_completed, soreness_report: {}, duration_seconds });
  };

  return (
    <View style={styles.runnerContainer} testID="fitness-runner">
      <View style={styles.runnerHeader}>
        <Pressable onPress={goBack} testID="fitness-runner-back">
          <Icon name="chevron-left" size={26} />
        </Pressable>
        <View style={{ flex: 1, marginLeft: 8 }}>
          <Text style={styles.kicker}>
            EXERCISE {idx + 1} / {workout.exercises_planned.length}
          </Text>
          <Text style={styles.headerTitle} numberOfLines={1}>
            {current.name}
          </Text>
        </View>
        <Pressable
          onPress={() => setInstructionsOpen(true)}
          style={styles.iconButton}
          testID="fitness-runner-info"
        >
          <Icon name="information-outline" size={22} />
        </Pressable>
      </View>

      <View style={styles.runnerProgress}>
        <View
          style={[
            styles.runnerProgressFill,
            { width: `${((idx + 1) / workout.exercises_planned.length) * 100}%` },
          ]}
        />
      </View>

      <ScrollView contentContainerStyle={styles.runnerScroll}>
        <View style={styles.exerciseSummary}>
          <Text style={styles.muted}>
            {humanMuscle(current.target_muscle)} · {current.difficulty}
          </Text>
          <Text style={styles.exerciseSpecBig}>
            {current.sets} sets × {current.reps} · rest {current.rest_seconds}s
          </Text>
        </View>

        <Text style={styles.sectionTitle}>Log your sets</Text>
        {exerciseLog.reps.map((reps, i) => (
          <View
            key={i}
            style={styles.setRow}
            testID={`fitness-set-row-${i}`}
          >
            <Text style={styles.setLabel}>Set {i + 1}</Text>
            <TextInput
              value={reps ? String(reps) : ""}
              onChangeText={(v) => logSet(i, Number(v.replace(/[^0-9]/g, "")) || 0)}
              placeholder="reps"
              placeholderTextColor={C.muted}
              keyboardType="number-pad"
              style={styles.setInput}
              testID={`fitness-set-input-${i}`}
            />
            <Pressable
              onPress={startRest}
              style={styles.restButton}
              testID={`fitness-rest-start-${i}`}
            >
              <Icon name="timer-outline" size={18} color={C.bg} />
              <Text style={styles.restButtonText}>Rest</Text>
            </Pressable>
          </View>
        ))}

        {timerRunning || timerSecs > 0 ? (
          <View style={styles.timerCard} testID="fitness-rest-timer">
            <Text style={styles.timerLabel}>REST</Text>
            <Text style={styles.timerValue}>{formatDuration(timerSecs)}</Text>
            <Pressable
              onPress={stopRest}
              style={styles.timerCancel}
              testID="fitness-rest-cancel"
            >
              <Text style={styles.timerCancelText}>Skip rest</Text>
            </Pressable>
          </View>
        ) : null}

        <View style={styles.controlsRow}>
          <Pressable
            onPress={prevExercise}
            disabled={idx === 0}
            style={[styles.secondaryButton, idx === 0 && { opacity: 0.4 }]}
            testID="fitness-prev-exercise"
          >
            <Icon name="chevron-left" size={20} />
            <Text style={styles.secondaryButtonText}>Previous</Text>
          </Pressable>
          <Pressable
            onPress={skipExercise}
            style={styles.secondaryButton}
            testID="fitness-skip-exercise"
          >
            <Icon name="skip-next" size={20} />
            <Text style={styles.secondaryButtonText}>Skip</Text>
          </Pressable>
        </View>

        {idx + 1 < workout.exercises_planned.length ? (
          <Pressable
            onPress={nextExercise}
            style={({ pressed }) => [
              styles.primaryButton,
              pressed && { opacity: 0.85 },
              { marginTop: 16 },
            ]}
            testID="fitness-next-exercise"
          >
            <Icon name="arrow-right" size={20} color={C.bg} />
            <Text style={styles.primaryButtonText}>Next exercise</Text>
          </Pressable>
        ) : (
          <Pressable
            onPress={finish}
            disabled={busy}
            style={({ pressed }) => [
              styles.primaryButton,
              (busy || pressed) && { opacity: 0.85 },
              { marginTop: 16 },
            ]}
            testID="fitness-finish-workout"
          >
            {busy ? (
              <ActivityIndicator color={C.bg} />
            ) : (
              <>
                <Icon name="check" size={20} color={C.bg} />
                <Text style={styles.primaryButtonText}>Finish workout</Text>
              </>
            )}
          </Pressable>
        )}
      </ScrollView>

      <Modal
        visible={instructionsOpen}
        animationType="slide"
        transparent
        onRequestClose={() => setInstructionsOpen(false)}
      >
        <View style={styles.modalBackdrop}>
          <View style={styles.modalSheet}>
            <View style={styles.modalHead}>
              <Text style={styles.modalTitle}>{current.name}</Text>
              <Pressable onPress={() => setInstructionsOpen(false)}>
                <Icon name="close" size={22} />
              </Pressable>
            </View>
            <ScrollView>
              <Text style={styles.kicker}>HOW TO</Text>
              {current.instructions.map((line, i) => (
                <Text key={i} style={styles.modalBody}>
                  {i + 1}. {line}
                </Text>
              ))}
              <Text style={styles.kicker}>COMMON MISTAKES</Text>
              {current.common_mistakes.map((m, i) => (
                <Text key={i} style={styles.modalBody}>
                  • {m}
                </Text>
              ))}
              <Text style={styles.kicker}>SAFETY</Text>
              {current.safety_notes.map((m, i) => (
                <Text key={i} style={styles.modalBody}>
                  • {m}
                </Text>
              ))}
              {current.alternatives.length > 0 ? (
                <>
                  <Text style={styles.kicker}>ALTERNATIVES</Text>
                  <Text style={styles.modalBody}>{current.alternatives.join(" · ")}</Text>
                </>
              ) : null}
            </ScrollView>
          </View>
        </View>
      </Modal>
    </View>
  );
}

// ---------------------------------------------------------------------------
// Complete
// ---------------------------------------------------------------------------
function WorkoutComplete({
  workout,
  onDone,
}: {
  workout: Workout;
  onDone: () => void;
  goBack: () => void;
  error: any;
  setError: any;
}) {
  const durationMin =
    workout.duration_seconds != null ? Math.round(workout.duration_seconds / 60) : 0;
  return (
    <View style={styles.completeContainer} testID="fitness-complete">
      <View style={styles.completeHero}>
        <Icon name="trophy-outline" size={64} color={C.orange} />
        <Text style={styles.completeTitle}>Workout complete</Text>
        <Text style={styles.muted}>
          {workout.split_label} · {durationMin} min
        </Text>
      </View>
      <View style={styles.completeStats}>
        <StatBox
          label="EXERCISES"
          value={String(
            (workout.exercises_completed || []).filter((e: any) => !e.skipped).length
          )}
          tint={C.orange}
        />
        <StatBox
          label="MUSCLES"
          value={String((workout.muscles_trained || []).length)}
          tint={C.green}
        />
        <StatBox label="MINUTES" value={String(durationMin)} tint={C.blue} />
      </View>
      <Pressable
        onPress={onDone}
        style={({ pressed }) => [
          styles.primaryButton,
          pressed && { opacity: 0.85 },
          { marginTop: 24 },
        ]}
        testID="fitness-complete-done"
      >
        <Icon name="check" size={20} color={C.bg} />
        <Text style={styles.primaryButtonText}>Back to Fitness</Text>
      </Pressable>
    </View>
  );
}

// ---------------------------------------------------------------------------
// History
// ---------------------------------------------------------------------------
function HistoryScreen({
  goBack,
  history,
}: {
  goBack: () => void;
  history: Workout[];
  error: any;
  setError: any;
}) {
  return (
    <View style={styles.container} testID="fitness-history">
      <ScreenHeader title="Workout history" subtitle="Recent sessions" goBack={goBack} />
      {history.length === 0 ? (
        <View style={styles.empty}>
          <Icon name="calendar-blank-outline" size={44} color={C.muted} />
          <Text style={styles.muted}>No workouts yet — start one to build your history.</Text>
        </View>
      ) : (
        <FlatList
          data={history}
          keyExtractor={(w) => w.workout_id}
          contentContainerStyle={{ paddingHorizontal: 20, paddingBottom: 100 }}
          renderItem={({ item }) => (
            <View style={styles.historyCard} testID={`fitness-history-${item.workout_id}`}>
              <View style={{ flex: 1 }}>
                <Text style={styles.cardTitle}>{item.split_label}</Text>
                <Text style={styles.muted}>
                  {item.status === "completed" && item.completed_at
                    ? new Date(item.completed_at).toLocaleString()
                    : `Status: ${item.status}`}
                </Text>
                <Text style={styles.muted}>
                  {(item.muscles_trained || item.muscles_planned || [])
                    .map(humanMuscle)
                    .join(" · ")}
                </Text>
              </View>
              <View
                style={[
                  styles.statusPill,
                  item.status === "completed"
                    ? { backgroundColor: "#3FB95020", borderColor: C.green }
                    : { backgroundColor: "#58A6FF20", borderColor: C.blue },
                ]}
              >
                <Text
                  style={{
                    color: item.status === "completed" ? C.green : C.blue,
                    fontSize: 11,
                    fontWeight: "800",
                  }}
                >
                  {item.status.toUpperCase()}
                </Text>
              </View>
            </View>
          )}
        />
      )}
    </View>
  );
}

// ---------------------------------------------------------------------------
// Assessment
// ---------------------------------------------------------------------------
function AssessmentScreen({
  goBack,
  assessments,
  onSubmit,
  busy,
  error,
}: {
  goBack: () => void;
  assessments: Assessment[];
  onSubmit: (a: Assessment) => void;
  busy: boolean;
  error: any;
  setError: any;
}) {
  const takenMarkers = new Set(assessments.map((a) => a.marker));
  const nextMarker = ["baseline", "month_1", "month_3", "month_6", "year_1"].find(
    (m) => !takenMarkers.has(m)
  );
  const [marker, setMarker] = useState<string>(nextMarker || "month_1");
  const [pushups, setPushups] = useState("");
  const [squats, setSquats] = useState("");
  const [plank, setPlank] = useState("");
  const [run, setRun] = useState("");
  const [weight, setWeight] = useState("");

  const submit = () => {
    onSubmit({
      marker,
      pushups_1min: pushups ? Number(pushups) : null,
      squats_1min: squats ? Number(squats) : null,
      plank_seconds: plank ? Number(plank) : null,
      run_1km_seconds: run ? Number(run) : null,
      weight_kg: weight ? Number(weight) : null,
    });
  };

  return (
    <KeyboardAvoidingView
      behavior={Platform.OS === "ios" ? "padding" : undefined}
      keyboardVerticalOffset={80}
      style={{ flex: 1, marginBottom: 90 }}
    >
      <ScrollView
        contentContainerStyle={styles.scroll}
        testID="fitness-assessment"
        keyboardShouldPersistTaps="handled"
      >
        <ScreenHeader
          title="Fitness assessment"
          subtitle="Track your baseline and monthly progress"
          goBack={goBack}
        />
        <Text style={styles.sectionTitle}>Which assessment?</Text>
        <View style={styles.chipRow}>
          {["baseline", "month_1", "month_3", "month_6", "year_1"].map((m) => (
            <Pressable
              key={m}
              onPress={() => setMarker(m)}
              style={[styles.pillChip, marker === m && styles.pillChipActive]}
              testID={`fitness-assessment-marker-${m}`}
            >
              <Text
                style={[styles.pillText, marker === m && { color: C.bg }]}
              >
                {m.replace("_", " ")}
              </Text>
            </Pressable>
          ))}
        </View>

        <AssessmentInput
          label="Push-ups in 1 minute"
          value={pushups}
          onChangeText={setPushups}
          testID="fitness-input-pushups"
        />
        <AssessmentInput
          label="Squats in 1 minute"
          value={squats}
          onChangeText={setSquats}
          testID="fitness-input-squats"
        />
        <AssessmentInput
          label="Plank duration (seconds)"
          value={plank}
          onChangeText={setPlank}
          testID="fitness-input-plank"
        />
        <AssessmentInput
          label="1 km run (seconds)"
          value={run}
          onChangeText={setRun}
          testID="fitness-input-run"
        />
        <AssessmentInput
          label="Weight (kg)"
          value={weight}
          onChangeText={setWeight}
          testID="fitness-input-weight"
        />

        {error ? <Text style={styles.errorText}>{error}</Text> : null}

        <Pressable
          onPress={submit}
          disabled={busy}
          style={({ pressed }) => [
            styles.primaryButton,
            (busy || pressed) && { opacity: 0.85 },
            { marginTop: 20 },
          ]}
          testID="fitness-assessment-submit"
        >
          {busy ? (
            <ActivityIndicator color={C.bg} />
          ) : (
            <>
              <Icon name="check" size={20} color={C.bg} />
              <Text style={styles.primaryButtonText}>Save assessment</Text>
            </>
          )}
        </Pressable>

        {assessments.length > 0 ? (
          <>
            <Text style={styles.sectionTitle}>Previous</Text>
            {assessments.map((a) => (
              <View key={a.assessment_id} style={styles.historyCard}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.cardTitle}>{a.marker.replace("_", " ")}</Text>
                  <Text style={styles.muted}>
                    {a.recorded_at ? new Date(a.recorded_at).toLocaleDateString() : ""}
                  </Text>
                  <Text style={styles.muted}>
                    {[
                      a.pushups_1min != null && `${a.pushups_1min} pushups`,
                      a.squats_1min != null && `${a.squats_1min} squats`,
                      a.plank_seconds != null && `${a.plank_seconds}s plank`,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </Text>
                </View>
              </View>
            ))}
          </>
        ) : null}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

// ---------------------------------------------------------------------------
// Progress
// ---------------------------------------------------------------------------
function ProgressScreen({
  goBack,
  request,
}: {
  goBack: () => void;
  request: (path: string, opts?: RequestInit) => Promise<any>;
  error: any;
  setError: any;
}) {
  const [data, setData] = useState<any | null>(null);
  useEffect(() => {
    request("/fitness/progress").then(setData).catch(() => setData({ empty: true }));
  }, [request]);

  return (
    <ScrollView style={styles.scrollShell} contentContainerStyle={styles.scroll} testID="fitness-progress">
      <ScreenHeader
        title="Your progress"
        subtitle="Baseline vs latest"
        goBack={goBack}
      />
      {!data ? (
        <ActivityIndicator color={C.orange} />
      ) : !data.baseline ? (
        <View style={styles.empty}>
          <Icon name="clipboard-outline" size={44} color={C.muted} />
          <Text style={styles.muted}>Log your Day 1 baseline to see progress.</Text>
        </View>
      ) : (
        <>
          <View style={styles.statsRow}>
            <StatBox
              label="LAST 4 WKS"
              value={String(data.consistency_last_4_weeks)}
              tint={C.orange}
            />
            <StatBox
              label="WKLY AVG"
              value={String(data.weekly_average)}
              tint={C.green}
            />
            <StatBox
              label="TRACKED"
              value={String(data.latest ? 1 : 0)}
              tint={C.blue}
            />
          </View>
          <Text style={styles.sectionTitle}>Deltas</Text>
          {[
            ["Push-ups (1 min)", data.deltas.pushups_1min],
            ["Squats (1 min)", data.deltas.squats_1min],
            ["Plank (s)", data.deltas.plank_seconds],
            ["1 km run (s)", data.deltas.run_1km_seconds],
            ["Weight (kg)", data.deltas.weight_kg],
          ].map(([label, delta]) => (
            <View key={label as string} style={styles.historyCard}>
              <View style={{ flex: 1 }}>
                <Text style={styles.cardTitle}>{label}</Text>
                <Text style={styles.muted}>vs baseline</Text>
              </View>
              <Text
                style={{
                  color:
                    delta == null ? C.muted : (delta as number) > 0 ? C.green : C.blue,
                  fontWeight: "800",
                  fontSize: 18,
                }}
              >
                {delta == null ? "—" : (delta as number) > 0 ? `+${delta}` : `${delta}`}
              </Text>
            </View>
          ))}
        </>
      )}
    </ScrollView>
  );
}

// ---------------------------------------------------------------------------
// Reusable bits
// ---------------------------------------------------------------------------
function ScreenHeader({
  title,
  subtitle,
  goBack,
}: {
  title: string;
  subtitle?: string;
  goBack: () => void;
}) {
  return (
    <View style={styles.header}>
      <Pressable onPress={goBack} style={styles.iconButton} testID="fitness-back">
        <Icon name="chevron-left" size={24} />
      </Pressable>
      <View style={{ flex: 1, marginLeft: 12 }}>
        <Text style={styles.kicker}>BODYFORGE</Text>
        <Text style={styles.headerTitle}>{title}</Text>
        {subtitle ? <Text style={styles.muted}>{subtitle}</Text> : null}
      </View>
    </View>
  );
}

function StatBox({ label, value, tint }: { label: string; value: string; tint: string }) {
  return (
    <View style={styles.statBox}>
      <Text style={[styles.statValue, { color: tint }]}>{value}</Text>
      <Text style={styles.statLabel}>{label}</Text>
    </View>
  );
}

function NavRow({
  icon,
  title,
  subtitle,
  onPress,
  testID,
}: {
  icon: string;
  title: string;
  subtitle: string;
  onPress: () => void;
  testID: string;
}) {
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => [styles.navRow, pressed && { opacity: 0.85 }]}
      testID={testID}
    >
      <Icon name={icon} size={22} color={C.orange} />
      <View style={{ flex: 1 }}>
        <Text style={styles.navTitle}>{title}</Text>
        <Text style={styles.muted}>{subtitle}</Text>
      </View>
      <Icon name="chevron-right" size={22} color={C.muted} />
    </Pressable>
  );
}

function AssessmentInput({
  label,
  value,
  onChangeText,
  testID,
}: {
  label: string;
  value: string;
  onChangeText: (v: string) => void;
  testID: string;
}) {
  return (
    <View style={{ marginTop: 12 }}>
      <Text style={styles.kicker}>{label.toUpperCase()}</Text>
      <TextInput
        value={value}
        onChangeText={(v) => onChangeText(v.replace(/[^0-9.]/g, ""))}
        placeholder="0"
        placeholderTextColor={C.muted}
        keyboardType="decimal-pad"
        style={styles.assessmentInput}
        testID={testID}
      />
    </View>
  );
}

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------
const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.bg, paddingBottom: 90 },
  scrollShell: { flex: 1, marginBottom: 90 },
  scroll: { padding: 20, paddingBottom: 40 },
  loading: {
    flex: 1,
    backgroundColor: C.bg,
    alignItems: "center",
    justifyContent: "center",
    gap: 10,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 18,
  },
  headerTitle: { color: C.text, fontSize: 24, fontWeight: "800", marginTop: 4 },
  iconButton: {
    width: 40,
    height: 40,
    borderRadius: 12,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
    alignItems: "center",
    justifyContent: "center",
  },
  kicker: { color: C.orange, fontSize: 11, fontWeight: "800", letterSpacing: 1.4 },
  muted: { color: C.muted, fontSize: 13, lineHeight: 18, marginTop: 3 },
  cardTitle: { color: C.text, fontSize: 16, fontWeight: "800" },
  sectionTitle: {
    color: C.text,
    fontSize: 15,
    fontWeight: "800",
    marginTop: 22,
    marginBottom: 10,
  },
  errorText: { color: "#FFB2AF", marginTop: 12 },
  baselineCard: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: C.card,
    borderColor: C.orange,
    borderWidth: 1,
    borderRadius: 16,
    padding: 14,
    marginBottom: 14,
  },
  resumeCard: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: C.orange,
    borderRadius: 16,
    padding: 16,
    marginBottom: 14,
  },
  statsRow: { flexDirection: "row", gap: 10, marginTop: 4 },
  statBox: {
    flex: 1,
    minHeight: 74,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: C.border,
    backgroundColor: C.card,
    padding: 12,
    justifyContent: "center",
  },
  statValue: { fontSize: 22, fontWeight: "800" },
  statLabel: { color: C.muted, fontSize: 10, fontWeight: "800", letterSpacing: 1, marginTop: 4 },
  primaryButton: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    minHeight: 54,
    borderRadius: 14,
    backgroundColor: C.orange,
    marginTop: 18,
  },
  primaryButtonText: { color: C.bg, fontSize: 15, fontWeight: "800" },
  secondaryButton: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    minHeight: 48,
    borderRadius: 12,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
  },
  secondaryButtonText: { color: C.text, fontWeight: "700" },
  recoveryGrid: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  recoveryChip: {
    minWidth: 96,
    borderWidth: 1,
    borderColor: C.border,
    borderRadius: 12,
    padding: 10,
    backgroundColor: C.card,
    flexShrink: 0,
  },
  recoveryMuscle: { color: C.text, fontWeight: "700", fontSize: 13 },
  recoveryTime: { fontWeight: "800", fontSize: 12, marginTop: 3, letterSpacing: 0.5 },
  navRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
    borderRadius: 14,
    padding: 14,
  },
  navTitle: { color: C.text, fontWeight: "800", fontSize: 15 },
  splitCard: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: C.card,
    borderColor: C.border,
    borderWidth: 1,
    borderRadius: 16,
    padding: 14,
  },
  splitCardActive: { borderColor: C.orange, backgroundColor: "#FF6B3510" },
  splitLabel: { color: C.text, fontSize: 16, fontWeight: "800" },
  splitMeta: { color: C.orange, fontSize: 11, fontWeight: "800", marginTop: 6, letterSpacing: 0.5 },
  chipRow: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  pillChip: {
    minHeight: 36,
    paddingHorizontal: 14,
    borderRadius: 999,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
  },
  pillChipActive: { backgroundColor: C.orange, borderColor: C.orange },
  pillText: { color: C.text, fontSize: 13, fontWeight: "700" },
  previewMetaCard: {
    flexDirection: "row",
    gap: 20,
    padding: 16,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: C.border,
    backgroundColor: C.card,
    marginBottom: 12,
  },
  previewMeta: { color: C.text, fontSize: 15, fontWeight: "700", marginTop: 6 },
  noteBanner: {
    flexDirection: "row",
    gap: 8,
    padding: 12,
    borderRadius: 12,
    backgroundColor: "#58A6FF15",
    borderWidth: 1,
    borderColor: "#58A6FF40",
    marginBottom: 12,
  },
  noteText: { color: C.blue, flex: 1, fontSize: 13, lineHeight: 18 },
  exerciseCard: {
    backgroundColor: C.card,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: C.border,
    padding: 14,
    marginBottom: 10,
  },
  exerciseRow: { flexDirection: "row", alignItems: "center", gap: 12 },
  exerciseIdx: {
    width: 34,
    height: 34,
    borderRadius: 10,
    backgroundColor: "#FF6B3520",
    alignItems: "center",
    justifyContent: "center",
  },
  exerciseIdxText: { color: C.orange, fontWeight: "800" },
  exerciseName: { color: C.text, fontSize: 15, fontWeight: "800" },
  exerciseSpec: { color: C.text, fontSize: 13, marginTop: 4, fontWeight: "600" },
  exerciseSpecBig: { color: C.text, fontSize: 20, fontWeight: "800", marginTop: 4 },
  progressionHint: { color: C.green, fontSize: 12, marginTop: 4, fontWeight: "700" },
  runnerContainer: { flex: 1, backgroundColor: C.bg, paddingBottom: 90 },
  runnerHeader: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 16,
    paddingVertical: 14,
    borderBottomWidth: 1,
    borderBottomColor: C.border,
  },
  runnerProgress: {
    height: 4,
    backgroundColor: C.card2,
    width: "100%",
  },
  runnerProgressFill: { height: 4, backgroundColor: C.orange },
  runnerScroll: { padding: 20, paddingBottom: 60 },
  exerciseSummary: {
    padding: 16,
    borderRadius: 14,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
  },
  setRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    marginTop: 10,
  },
  setLabel: { color: C.text, fontWeight: "800", width: 60 },
  setInput: {
    flex: 1,
    minHeight: 46,
    borderWidth: 1,
    borderColor: C.border,
    borderRadius: 12,
    backgroundColor: C.card,
    color: C.text,
    paddingHorizontal: 12,
    fontSize: 15,
    textAlign: "center",
  },
  restButton: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 14,
    minHeight: 46,
    borderRadius: 12,
    backgroundColor: C.orange,
  },
  restButtonText: { color: C.bg, fontWeight: "800", fontSize: 12 },
  timerCard: {
    marginTop: 16,
    padding: 20,
    borderRadius: 16,
    backgroundColor: "#FF6B3515",
    borderColor: C.orange,
    borderWidth: 1,
    alignItems: "center",
  },
  timerLabel: { color: C.orange, fontSize: 11, fontWeight: "800", letterSpacing: 1.6 },
  timerValue: { color: C.text, fontSize: 44, fontWeight: "800", marginTop: 6 },
  timerCancel: { marginTop: 8 },
  timerCancelText: { color: C.muted, fontWeight: "700" },
  controlsRow: { flexDirection: "row", gap: 10, marginTop: 20 },
  historyCard: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
    borderRadius: 14,
    padding: 14,
    marginBottom: 10,
  },
  statusPill: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
    borderWidth: 1,
  },
  empty: {
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 60,
    gap: 8,
  },
  completeContainer: {
    flex: 1,
    backgroundColor: C.bg,
    padding: 30,
    paddingBottom: 100,
    justifyContent: "center",
  },
  completeHero: { alignItems: "center", gap: 6, marginBottom: 24 },
  completeTitle: { color: C.text, fontSize: 28, fontWeight: "800", marginTop: 6 },
  completeStats: { flexDirection: "row", gap: 10 },
  assessmentInput: {
    minHeight: 48,
    marginTop: 6,
    borderWidth: 1,
    borderColor: C.border,
    borderRadius: 12,
    backgroundColor: C.card,
    color: C.text,
    paddingHorizontal: 14,
    fontSize: 16,
  },
  modalBackdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.55)",
    justifyContent: "flex-end",
  },
  modalSheet: {
    backgroundColor: C.bg,
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    padding: 18,
    maxHeight: "80%",
  },
  modalHead: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 12,
  },
  modalTitle: { color: C.text, fontSize: 18, fontWeight: "800" },
  modalBody: { color: C.text, fontSize: 14, marginTop: 6, lineHeight: 20 },
});
