use std::io::Read;
use std::time::Duration;

use reqwest::blocking::{Client, RequestBuilder};
use reqwest::header::{HeaderValue, ACCEPT, AUTHORIZATION};
use reqwest::{redirect, StatusCode, Url};
use serde::{de::DeserializeOwned, Deserialize};

use crate::Result;

mod sync;
mod upload;
pub use sync::{
    CvatFrameMapping, CvatSnapshot, CvatSyncPlan, CvatSyncResult, FrameReview, SyncAnnotation,
    SyncDecision, SyncResolution, SyncWarning,
};
pub use upload::{CvatUploadPlan, CvatUploadProgress};

const MAX_RESPONSE: u64 = 1024 * 1024;
const PAGE_SIZE: u64 = 50;
const MAX_PAGES: u64 = 20;

pub struct CvatClient {
    base: Url,
    http: Client,
    authorization: HeaderValue,
}

#[derive(Debug, PartialEq, Eq, Deserialize)]
pub struct CvatAccount {
    pub id: u64,
    pub username: String,
}

#[derive(Debug, PartialEq, Eq)]
pub struct CvatConnection {
    pub version: String,
    pub account: CvatAccount,
}

#[derive(Debug, PartialEq, Eq, Deserialize)]
pub struct CvatJob {
    pub id: u64,
    pub task_id: u64,
    pub stage: String,
    pub state: String,
}

#[derive(Deserialize)]
struct ServerAbout {
    version: String,
}

#[derive(Deserialize)]
struct JobPage {
    results: Vec<CvatJob>,
    next: Option<String>,
}

impl CvatClient {
    pub fn connect(server: &str, token: &str) -> Result<Self> {
        let base = server_url(server)?;
        let token = validate_access_token(token)?;
        let mut authorization = HeaderValue::from_str(&format!("Bearer {token}"))
            .map_err(|_| "Enter a valid CVAT personal access token.")?;
        authorization.set_sensitive(true);
        let mut builder = Client::builder()
            .connect_timeout(Duration::from_secs(5))
            .timeout(Duration::from_secs(10))
            .redirect(redirect::Policy::none())
            .retry(reqwest::retry::never());
        if is_loopback(&base) {
            builder = builder.no_proxy();
        }
        let http = builder
            .build()
            .map_err(|_| "Could not initialize the CVAT HTTP client.")?;
        Ok(Self {
            base,
            http,
            authorization,
        })
    }

    pub fn check(&self) -> Result<CvatConnection> {
        let about: ServerAbout = self.get("api/server/about")?;
        if about.version.trim().is_empty() {
            return Err("The CVAT server did not report a version.".into());
        }
        let account: CvatAccount = self.get("api/users/self")?;
        if account.id == 0 || account.username.trim().is_empty() {
            return Err("The CVAT server did not return an authenticated account.".into());
        }
        Ok(CvatConnection {
            version: about.version,
            account,
        })
    }

    pub fn jobs_for_task(&self, task_id: u64) -> Result<Vec<CvatJob>> {
        if task_id == 0 {
            return Err("Enter a positive CVAT task ID.".into());
        }
        let mut jobs = Vec::new();
        let mut seen = std::collections::BTreeSet::new();
        for page in 1..=MAX_PAGES {
            let response: JobPage = self.get(&format!(
                "api/jobs?task_id={task_id}&page={page}&page_size={PAGE_SIZE}&sort=id"
            ))?;
            for job in response.results {
                if job.task_id != task_id || job.id == 0 || !seen.insert(job.id) {
                    return Err(
                        "The CVAT server returned inconsistent job results. Reload the task."
                            .into(),
                    );
                }
                jobs.push(job);
            }
            if response.next.is_none() {
                return Ok(jobs);
            }
        }
        Err(
            "This task has too many jobs to display here. Open the task in CVAT to browse them."
                .into(),
        )
    }

    pub fn job_url(&self, job: &CvatJob) -> Result<String> {
        Ok(self
            .base
            .join(&format!("tasks/{}/jobs/{}", job.task_id, job.id))?
            .into())
    }

    fn get<T: DeserializeOwned>(&self, endpoint: &str) -> Result<T> {
        self.send(self.http.get(self.base.join(endpoint)?))
    }

    fn send<T: DeserializeOwned>(&self, request: RequestBuilder) -> Result<T> {
        let response = request
            .header(ACCEPT, "application/json")
            .header(AUTHORIZATION, self.authorization.clone())
            .send()
            .map_err(|error| {
                if error.is_timeout() {
                    "The CVAT server did not respond in time."
                } else {
                    "Could not reach the CVAT server. Check the URL and connection."
                }
            })?;
        let status = response.status();
        if !status.is_success() {
            return Err(HttpFailure(status).into());
        }
        let mut bytes = Vec::new();
        response
            .take(MAX_RESPONSE + 1)
            .read_to_end(&mut bytes)
            .map_err(|_| "Could not read the CVAT server response.")?;
        if bytes.len() as u64 > MAX_RESPONSE {
            return Err("The CVAT server response exceeded the size limit.".into());
        }
        serde_json::from_slice(&bytes)
            .map_err(|_| "The server returned an unexpected CVAT response.".into())
    }
}

#[derive(Debug)]
struct HttpFailure(StatusCode);

impl std::error::Error for HttpFailure {}

impl std::fmt::Display for HttpFailure {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self.0 {
            StatusCode::UNAUTHORIZED | StatusCode::FORBIDDEN => {
                formatter.write_str("CVAT denied access. Check the token and account permissions.")
            }
            StatusCode::NOT_FOUND => {
                formatter.write_str("CVAT could not find the requested endpoint or task.")
            }
            status if status.is_redirection() => {
                formatter.write_str("The CVAT server redirected the request. Enter its final URL.")
            }
            status => write!(
                formatter,
                "The CVAT server returned HTTP {}.",
                status.as_u16()
            ),
        }
    }
}

/// Normalizes a CVAT deployment URL for use as a local credential key.
pub fn canonical_server_url(input: &str) -> Result<String> {
    Ok(server_url(input)?.into())
}

/// Checks the token format without making a request.
pub fn validate_access_token(token: &str) -> Result<&str> {
    let token = token.trim();
    if token.is_empty() || !token.bytes().all(|byte| byte.is_ascii_graphic()) {
        return Err("Enter a valid CVAT personal access token.".into());
    }
    Ok(token)
}

fn server_url(input: &str) -> Result<Url> {
    let mut url = Url::parse(input.trim()).map_err(|_| "Enter a complete CVAT server URL.")?;
    if url.host().is_none()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.query().is_some()
        || url.fragment().is_some()
    {
        return Err(
            "Enter a CVAT server URL without credentials, query parameters, or a fragment.".into(),
        );
    }
    if url.scheme() != "https" && !(url.scheme() == "http" && is_loopback(&url)) {
        return Err("Use HTTPS for CVAT servers outside this computer.".into());
    }
    if !url.path().ends_with('/') {
        url.path_segments_mut()
            .map_err(|_| "Enter a complete CVAT server URL.")?
            .push("");
    }
    Ok(url)
}

fn is_loopback(url: &Url) -> bool {
    let Some(host) = url.host_str() else {
        return false;
    };
    host.eq_ignore_ascii_case("localhost")
        || host
            .trim_matches(['[', ']'])
            .parse::<std::net::IpAddr>()
            .is_ok_and(|address| address.is_loopback())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{BufRead, BufReader, Write};
    use std::net::TcpListener;
    use std::thread;
    use std::time::Instant;

    #[test]
    fn accepts_https_and_local_http_with_a_deployment_prefix() -> Result<()> {
        for local in [
            "http://localhost:8080",
            "http://127.0.0.1",
            "http://[::1]:8080",
        ] {
            assert!(is_loopback(&server_url(local)?));
        }
        let url = server_url("https://labels.example.test/cvat")?;
        assert_eq!(
            url.join("api/users/self")?.as_str(),
            "https://labels.example.test/cvat/api/users/self"
        );
        for bad in [
            "http://labels.example.test",
            "http://localhost.example.test",
            "file:///tmp/cvat",
            "https://admin:password@labels.example.test",
            "https://labels.example.test?token=xyz",
            "https://labels.example.test/#test",
            "labels.example.test",
        ] {
            assert!(server_url(bad).is_err(), "{bad}");
        }
        assert!(CvatClient::connect("https://labels.example.test", "bad token").is_err());
        assert!(
            CvatClient::connect("https://labels.example.test", "token\r\nHeader: injected")
                .is_err()
        );
        Ok(())
    }

    struct Reply {
        path: &'static str,
        status: &'static str,
        headers: &'static str,
        body: &'static str,
    }

    fn fixture(replies: Vec<Reply>) -> (String, thread::JoinHandle<()>) {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        listener.set_nonblocking(true).unwrap();
        let base = format!("http://{}/cvat", listener.local_addr().unwrap());
        let worker = thread::spawn(move || {
            for reply in replies {
                let deadline = Instant::now() + Duration::from_secs(10);
                let mut stream = loop {
                    match listener.accept() {
                        Ok((stream, _)) => break stream,
                        Err(error)
                            if error.kind() == std::io::ErrorKind::WouldBlock
                                && Instant::now() < deadline =>
                        {
                            thread::sleep(Duration::from_millis(5));
                        }
                        Err(error) => panic!("Missing CVAT request for {}: {error}", reply.path),
                    }
                };
                stream.set_nonblocking(false).unwrap();
                stream
                    .set_read_timeout(Some(Duration::from_secs(2)))
                    .unwrap();
                let mut reader = BufReader::new(&stream);
                let mut first = String::new();
                reader.read_line(&mut first).unwrap();
                assert_eq!(first.trim_end(), format!("GET {} HTTP/1.1", reply.path));
                let headers: Vec<_> = reader
                    .lines()
                    .map(|line| line.unwrap())
                    .take_while(|line| !line.is_empty())
                    .collect();
                assert!(headers
                    .iter()
                    .any(|line| line.eq_ignore_ascii_case("Authorization: Bearer fixture-token")));
                write!(
                    stream, "HTTP/1.1 {}\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: {}\r\n{}\r\n{}",
                    reply.status, reply.body.len(), reply.headers, reply.body,
                ).unwrap();
            }
        });
        (base, worker)
    }

    #[test]
    #[ignore = "requires access to a local TCP socket"]
    fn verifies_account_and_builds_job_links_from_paged_api_results() -> Result<()> {
        let (base, worker) = fixture(vec![
            Reply {
                path: "/cvat/api/server/about",
                status: "200 OK",
                headers: "",
                body: r#"{"version":"2.82.0"}"#,
            },
            Reply {
                path: "/cvat/api/users/self",
                status: "200 OK",
                headers: "",
                body: r#"{"id":9,"username":"reviewer"}"#,
            },
            Reply {
                path: "/cvat/api/jobs?task_id=4&page=1&page_size=50&sort=id",
                status: "200 OK",
                headers: "",
                body: r#"{"results":[{"id":17,"task_id":4,"stage":"annotation","state":"in progress"}],"next":"https://other.invalid/next"}"#,
            },
            Reply {
                path: "/cvat/api/jobs?task_id=4&page=2&page_size=50&sort=id",
                status: "200 OK",
                headers: "",
                body: r#"{"results":[{"id":19,"task_id":4,"stage":"validation","state":"new"}],"next":null}"#,
            },
        ]);
        let client = CvatClient::connect(&base, "fixture-token")?;
        let connection = client.check()?;
        assert_eq!(connection.version, "2.82.0");
        assert_eq!(connection.account.username, "reviewer");
        let jobs = client.jobs_for_task(4)?;
        assert_eq!(jobs.iter().map(|job| job.id).collect::<Vec<_>>(), [17, 19]);
        assert_eq!(client.job_url(&jobs[0])?, format!("{base}/tasks/4/jobs/17"));
        worker.join().unwrap();
        Ok(())
    }

    #[test]
    #[ignore = "requires access to a local TCP socket"]
    fn declines_redirects_and_reports_rejected_tokens_without_echoing_response_bodies() -> Result<()>
    {
        for (status, headers, expected) in [
            (
                "302 Found",
                "Location: https://other.invalid/api/server/about\r\n",
                "redirected",
            ),
            ("401 Unauthorized", "", "denied access"),
            ("200 OK", "", "unexpected CVAT response"),
        ] {
            let (base, worker) = fixture(vec![Reply {
                path: "/cvat/api/server/about",
                status,
                headers,
                body: "fixture-token",
            }]);
            let client = CvatClient::connect(&base, "fixture-token")?;
            let error = client.check().unwrap_err().to_string();
            assert!(error.contains(expected), "{error}");
            assert!(!error.contains("fixture-token"));
            worker.join().unwrap();
        }
        Ok(())
    }
}
