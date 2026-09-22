use std::env;
use std::fs;
use std::io::{self, Read, Write};

use ppc_core::{decode, encode, Params};

fn read_all(path: &str) -> io::Result<Vec<u8>> {
    if path == "-" {
        let mut data = Vec::new();
        io::stdin().read_to_end(&mut data)?;
        return Ok(data);
    }
    fs::read(path)
}

fn write_all(path: &str, data: &[u8]) -> io::Result<()> {
    if path == "-" {
        io::stdout().write_all(data)?;
        return Ok(());
    }
    fs::write(path, data)
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() != 4 || (args[1] != "c" && args[1] != "d") {
        eprintln!("usage: ppc-rs c|d INPUT OUTPUT");
        std::process::exit(2);
    }

    let input = match read_all(&args[2]) {
        Ok(data) => data,
        Err(error) => {
            eprintln!("error: {error}");
            std::process::exit(1);
        }
    };

    let output = if args[1] == "c" {
        encode(&input, Params::default())
    } else {
        match decode(&input) {
            Ok(data) => data,
            Err(error) => {
                eprintln!("error: {error}");
                std::process::exit(1);
            }
        }
    };

    if let Err(error) = write_all(&args[3], &output) {
        eprintln!("error: {error}");
        std::process::exit(1);
    }
}
