//! 語音介面（STT / TTS）與 WAV 工具。

use async_trait::async_trait;

/// 一段上傳的語音（原始 PCM s16le）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AudioClip {
    pub pcm: Vec<u8>,
    pub sample_rate: u32,
    pub channels: u8,
}

impl AudioClip {
    /// 語音長度（毫秒）。
    pub fn duration_ms(&self) -> u64 {
        let bytes_per_sec = self.sample_rate as u64 * self.channels.max(1) as u64 * 2;
        if bytes_per_sec == 0 {
            return 0;
        }
        self.pcm.len() as u64 * 1000 / bytes_per_sec
    }
}

/// 合成好的音檔。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SynthesizedAudio {
    pub bytes: Vec<u8>,
    /// 例如 `audio/wav`、`audio/mpeg`。
    pub content_type: String,
}

/// 語音外掛：語音辨識與語音合成。
#[async_trait]
pub trait SpeechProvider: Send + Sync {
    fn name(&self) -> &str;
    /// 語音辨識，回傳文字（可能為空字串）。
    async fn transcribe(&self, clip: &AudioClip) -> anyhow::Result<String>;
    /// 語音合成。
    async fn synthesize(&self, text: &str) -> anyhow::Result<SynthesizedAudio>;
}

/// 由 PCM s16le 建立 WAV 檔。
pub fn pcm_to_wav(pcm: &[u8], sample_rate: u32, channels: u8) -> Vec<u8> {
    let channels = channels.max(1) as u16;
    let bits: u16 = 16;
    let block_align = channels * bits / 8;
    let byte_rate = sample_rate * block_align as u32;
    let data_len = pcm.len() as u32;
    let mut out = Vec::with_capacity(44 + pcm.len());
    out.extend_from_slice(b"RIFF");
    out.extend_from_slice(&(36 + data_len).to_le_bytes());
    out.extend_from_slice(b"WAVE");
    out.extend_from_slice(b"fmt ");
    out.extend_from_slice(&16u32.to_le_bytes());
    out.extend_from_slice(&1u16.to_le_bytes()); // PCM
    out.extend_from_slice(&channels.to_le_bytes());
    out.extend_from_slice(&sample_rate.to_le_bytes());
    out.extend_from_slice(&byte_rate.to_le_bytes());
    out.extend_from_slice(&block_align.to_le_bytes());
    out.extend_from_slice(&bits.to_le_bytes());
    out.extend_from_slice(b"data");
    out.extend_from_slice(&data_len.to_le_bytes());
    out.extend_from_slice(pcm);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wav_header() {
        let wav = pcm_to_wav(&[0u8; 3200], 16000, 1);
        assert_eq!(wav.len(), 44 + 3200);
        assert_eq!(&wav[0..4], b"RIFF");
        assert_eq!(&wav[8..12], b"WAVE");
        assert_eq!(u32::from_le_bytes(wav[24..28].try_into().unwrap()), 16000);
        assert_eq!(u32::from_le_bytes(wav[40..44].try_into().unwrap()), 3200);
        let clip = AudioClip {
            pcm: vec![0; 32000],
            sample_rate: 16000,
            channels: 1,
        };
        assert_eq!(clip.duration_ms(), 1000);
    }
}
