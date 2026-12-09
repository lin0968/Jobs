//! 記憶體內的媒體暫存：TTS 音檔、各裝置最新的鏡頭影格。

use std::collections::{HashMap, VecDeque};
use std::sync::Mutex;
use std::time::SystemTime;

use crate::speech::SynthesizedAudio;

/// TTS 音檔快取（utterance_id → 音檔），只保留最近 `capacity` 筆。
#[derive(Debug)]
pub struct TtsCache {
    capacity: usize,
    inner: Mutex<(HashMap<String, SynthesizedAudio>, VecDeque<String>)>,
}

impl Default for TtsCache {
    fn default() -> Self {
        Self::new(64)
    }
}

impl TtsCache {
    pub fn new(capacity: usize) -> Self {
        Self {
            capacity: capacity.max(1),
            inner: Mutex::new((HashMap::new(), VecDeque::new())),
        }
    }

    pub fn insert(&self, id: impl Into<String>, audio: SynthesizedAudio) {
        let id = id.into();
        let mut g = self.inner.lock().unwrap();
        if g.0.insert(id.clone(), audio).is_none() {
            g.1.push_back(id);
        }
        while g.1.len() > self.capacity {
            if let Some(old) = g.1.pop_front() {
                g.0.remove(&old);
            }
        }
    }

    pub fn get(&self, id: &str) -> Option<SynthesizedAudio> {
        self.inner.lock().unwrap().0.get(id).cloned()
    }
}

/// 一張鏡頭影格。
#[derive(Debug, Clone)]
pub struct Frame {
    pub jpeg: Vec<u8>,
    pub received_at: SystemTime,
}

/// 各裝置最新的鏡頭影格（給之後的視覺工具使用）。
#[derive(Debug, Default)]
pub struct FrameStore {
    frames: Mutex<HashMap<String, Frame>>,
}

impl FrameStore {
    pub fn put(&self, device_id: impl Into<String>, jpeg: Vec<u8>) {
        self.frames.lock().unwrap().insert(
            device_id.into(),
            Frame {
                jpeg,
                received_at: SystemTime::now(),
            },
        );
    }

    pub fn latest(&self, device_id: &str) -> Option<Frame> {
        self.frames.lock().unwrap().get(device_id).cloned()
    }

    /// 任一裝置中最新的影格。
    pub fn latest_any(&self) -> Option<(String, Frame)> {
        self.frames
            .lock()
            .unwrap()
            .iter()
            .max_by_key(|(_, f)| f.received_at)
            .map(|(k, f)| (k.clone(), f.clone()))
    }

    pub fn devices(&self) -> Vec<String> {
        self.frames.lock().unwrap().keys().cloned().collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tts_cache_evicts() {
        let c = TtsCache::new(2);
        let a = SynthesizedAudio {
            bytes: vec![1],
            content_type: "audio/wav".into(),
        };
        c.insert("a", a.clone());
        c.insert("b", a.clone());
        c.insert("c", a);
        assert!(c.get("a").is_none());
        assert!(c.get("c").is_some());
    }
}
