//! Temporary per-stage timing counters for profiling world generation. Not for shipping.

use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;

use crate::chunk_system::chunk_state::StagedChunkEnum;

const STAGES: usize = StagedChunkEnum::COUNT;

pub static NANOS: [AtomicU64; STAGES] = [const { AtomicU64::new(0) }; STAGES];
pub static COUNTS: [AtomicU64; STAGES] = [const { AtomicU64::new(0) }; STAGES];
pub static TOTAL: AtomicU64 = AtomicU64::new(0);

pub fn record(stage: StagedChunkEnum, elapsed: Duration) {
    let index = stage as usize;
    NANOS[index].fetch_add(elapsed.as_nanos() as u64, Ordering::Relaxed);
    COUNTS[index].fetch_add(1, Ordering::Relaxed);
    let total = TOTAL.fetch_add(1, Ordering::Relaxed) + 1;
    if total % 4096 == 0 {
        let mut line = String::new();
        for i in 0..STAGES {
            let count = COUNTS[i].load(Ordering::Relaxed);
            if count == 0 {
                continue;
            }
            let ms = NANOS[i].load(Ordering::Relaxed) as f64 / 1_000_000.0;
            line.push_str(&format!("{}: {:.1}ms/{} ", i, ms, count));
        }
        tracing::info!("stage profile after {total} stages: {line}");
    }
}
