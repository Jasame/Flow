//! Windows: scheduled toasts (ToastNotifier.AddToSchedule). Windows shows them at the time even when 语流 is
//! closed. They belong to the app's AppUserModelID — the bundle identifier, which the installer puts on the
//! Start-menu shortcut — and a click opens flowlang://review, which starts 语流 on the review page.

use super::{silent, tag_of, toast_xml, Permission};
use crate::schedule::Planned;
use std::sync::OnceLock;
use windows::core::HSTRING;
use windows::Data::Xml::Dom::XmlDocument;
use windows::Foundation::DateTime;
use windows::UI::Notifications::{
    NotificationSetting, ScheduledToastNotification, ToastNotification, ToastNotificationManager,
    ToastNotifier,
};

static AUMID: OnceLock<String> = OnceLock::new();

pub fn init(identifier: &str, _on_click: impl Fn(Option<&'static str>) + Send + Sync + 'static) {
    let _ = AUMID.set(identifier.to_string());
    // the taskbar and the toasts know this process as the installed 语流
    unsafe {
        let _ = windows::Win32::UI::Shell::SetCurrentProcessExplicitAppUserModelID(&HSTRING::from(
            identifier,
        ));
    }
}

fn notifier() -> Result<ToastNotifier, String> {
    let id = AUMID.get().ok_or("not initialised")?;
    ToastNotificationManager::CreateToastNotifierWithId(&HSTRING::from(id.as_str()))
        .map_err(|e| e.message().to_string())
}

pub fn permission() -> Permission {
    match notifier().and_then(|n| n.Setting().map_err(|e| e.message().to_string())) {
        Ok(NotificationSetting::Enabled) => Permission::Granted,
        Ok(_) => Permission::Denied, // off in 设置 → 系统 → 通知, by policy, or not installed
        Err(_) => Permission::Undetermined,
    }
}

/// Windows never asks: notifications are on unless turned off in Settings. Before the first toast Windows may
/// not know the app yet (Setting() fails: 'undetermined'), which is not a no.
pub fn ask() -> bool {
    permission() != Permission::Denied
}

fn doc(title: &str, body: &str, launch: &str) -> Result<XmlDocument, String> {
    let d = XmlDocument::new().map_err(|e| e.message().to_string())?;
    d.LoadXml(&HSTRING::from(toast_xml(title, body, launch, silent())))
        .map_err(|e| e.message().to_string())?;
    Ok(d)
}

/// epoch seconds → Windows FILETIME ticks (100 ns since 1601)
fn when(at: i64) -> DateTime {
    DateTime {
        UniversalTime: (at + 11_644_473_600) * 10_000_000,
    }
}

/// What Windows has queued: (tag, when it fires, epoch seconds).
pub fn pending() -> Vec<(String, Option<i64>)> {
    let Ok(n) = notifier() else { return vec![] };
    let Ok(list) = n.GetScheduledToastNotifications() else {
        return vec![];
    };
    let mut v: Vec<_> = list
        .into_iter()
        .map(|s| {
            let tag = s.Tag().map(|t| t.to_string()).unwrap_or_default();
            let at = s
                .DeliveryTime()
                .ok()
                .map(|d| d.UniversalTime / 10_000_000 - 11_644_473_600);
            (tag, at)
        })
        .collect();
    v.sort_by_key(|x| x.1);
    v
}

/// The toasts shown and still in the notification centre (their tags; the smoke test's has none: "").
pub fn delivered() -> Vec<String> {
    let (Some(id), Ok(h)) = (AUMID.get(), ToastNotificationManager::History()) else {
        return vec![];
    };
    let Ok(list) = h.GetHistoryWithId(&HSTRING::from(id.as_str())) else {
        return vec![];
    };
    list.into_iter()
        .map(|t| t.Tag().map(|s| s.to_string()).unwrap_or_default())
        .collect()
}

fn remove_pending(n: &ToastNotifier) -> Result<(), String> {
    let list = n
        .GetScheduledToastNotifications()
        .map_err(|e| e.message().to_string())?;
    super::remove_all(list, |s| {
        n.RemoveFromSchedule(&s)
            .map_err(|e| e.message().to_string())
    })
}

pub fn clear() {
    if let Err(e) = notifier().and_then(|n| remove_pending(&n)) {
        log::warn!("reminders not cleared: {e}");
    }
}

/// The reminders already shown (the notification centre): an account change takes the last account's away.
pub fn clear_shown() {
    if let (Some(id), Ok(h)) = (AUMID.get(), ToastNotificationManager::History()) {
        let _ = h.ClearWithId(&HSTRING::from(id.as_str()));
    }
}

/// A click opens <scheme>://review (word reminders) or <scheme>://open (the day's plan), which starts 语流 there.
pub fn schedule(items: &[Planned], scheme: &str) -> Result<usize, String> {
    let n = notifier()?;
    remove_pending(&n)?;
    let mut done = 0;
    for p in items {
        let launch = format!(
            "{scheme}://{}",
            match p.route {
                "/review" => "review",
                "/walk" => "walk",
                _ => "open",
            }
        );
        let st = ScheduledToastNotification::CreateScheduledToastNotification(
            &doc(&p.title, &p.body, &launch)?,
            when(p.at),
        )
        .map_err(|e| e.message().to_string())?;
        st.SetTag(&HSTRING::from(tag_of(&p.id)))
            .map_err(|e| e.message().to_string())?;
        let _ = st.SetGroup(&HSTRING::from("review"));
        n.AddToSchedule(&st).map_err(|e| e.message().to_string())?;
        done += 1;
    }
    Ok(done)
}

pub fn show_now(title: &str, body: &str, launch: &str) -> Result<(), String> {
    let t = ToastNotification::CreateToastNotification(&doc(title, body, launch)?)
        .map_err(|e| e.message().to_string())?;
    notifier()?.Show(&t).map_err(|e| e.message().to_string())
}

#[cfg(test)]
mod tests {
    #[test]
    fn filetime() {
        // 1970-01-01 is 11644473600 s after 1601-01-01
        assert_eq!(super::when(0).UniversalTime, 116_444_736_000_000_000);
    }
}
