use std::env;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};

#[cfg(unix)]
use std::os::fd::{AsFd, IntoRawFd};
#[cfg(unix)]
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};

use ppc_core::{decode_limited, try_encode, Params, DEFAULT_MAX_OUTPUT_SIZE};

#[cfg(unix)]
fn stream_metadata(stream: impl AsFd) -> io::Result<fs::Metadata> {
    File::from(stream.as_fd().try_clone_to_owned()?).metadata()
}

fn check_destination(source: &str, target: &str) -> io::Result<()> {
    let named = if target == "-" {
        None
    } else {
        match fs::symlink_metadata(target) {
            Ok(info) if info.is_file() => Some(info),
            Ok(_) => {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "output must be a regular file",
                ));
            }
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(()),
            Err(e) => return Err(e),
        }
    };
    #[cfg(unix)]
    let same_file = {
        let input = if source == "-" {
            stream_metadata(io::stdin())?
        } else {
            fs::metadata(source)?
        };
        let output = match named {
            Some(info) => info,
            None => stream_metadata(io::stdout())?,
        };
        input.is_file() && input.dev() == output.dev() && input.ino() == output.ino()
    };
    #[cfg(not(unix))]
    let same_file = named.is_some()
        && source != "-"
        && fs::canonicalize(source)? == fs::canonicalize(target)?;
    if same_file {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "input and output refer to the same file",
        ));
    }
    Ok(())
}

fn read_all(path: &str) -> io::Result<Vec<u8>> {
    if path == "-" {
        let mut data = Vec::new();
        io::stdin().read_to_end(&mut data)?;
        return Ok(data);
    }
    fs::read(path)
}

fn create_sibling(target: &Path) -> io::Result<(File, PathBuf)> {
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    options.mode(0o600);
    for id in 0..128 {
        let temp = target.with_file_name(format!(".ppc-{}-{id}", std::process::id()));
        if temp == target {
            continue;
        }
        match options.open(&temp) {
            Ok(file) => return Ok((file, temp)),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
    }
    Err(io::Error::new(
        io::ErrorKind::AlreadyExists,
        "cannot create temporary output",
    ))
}

#[cfg(unix)]
fn finish(file: File) -> io::Result<()> {
    // File::drop discards close errors. Transfer sole ownership to close
    // and never retry it, even if the kernel reports an interrupted close.
    let fd = file.into_raw_fd();
    // SAFETY: fd was an open File and no Rust object still owns it.
    if unsafe { libc::close(fd) } != 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

#[cfg(not(unix))]
fn finish(file: File) -> io::Result<()> {
    file.sync_all()
}

fn write_all(source: &str, target: &str, data: &[u8]) -> io::Result<()> {
    if target == "-" {
        let mut stdout = io::stdout().lock();
        stdout.write_all(data)?;
        return stdout.flush();
    }
    let (mut file, temp) = create_sibling(Path::new(target))?;
    let result = (|| {
        file.write_all(data)?;
        file.flush()?;
        finish(file)?;
        check_destination(source, target)?;
        fs::rename(&temp, target)
    })();
    if result.is_err() {
        let _ = fs::remove_file(temp);
    }
    result
}

fn usage() -> ! {
    eprintln!("usage: ppc-rs c INPUT OUTPUT | ppc-rs d [--max-output-bytes N] INPUT OUTPUT");
    std::process::exit(2)
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = env::args().collect();
    let (mode, source, target, limit) = match &args[1..] {
        [mode, input, output] if mode == "c" || mode == "d" => {
            (mode, input, output, DEFAULT_MAX_OUTPUT_SIZE)
        }
        [mode, flag, value, input, output]
            if mode == "d" && flag == "--max-output-bytes"
                && value.bytes().all(|b| b.is_ascii_digit()) =>
        {
            let limit = value.parse::<usize>().unwrap_or_else(|_| usage());
            (mode, input, output, limit)
        }
        _ => usage(),
    };
    check_destination(source, target)?;
    let input = read_all(source)?;
    let output = if mode == "c" {
        try_encode(&input, Params::default())?
    } else {
        decode_limited(&input, limit)?
    };
    write_all(source, target, &output)?;
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("error: {error}");
        std::process::exit(1);
    }
}
