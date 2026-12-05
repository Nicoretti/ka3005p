//! This library helps connect to common power lab bench supplies from Tenma, Farnell, Stamos, Korad, Velleman, RS and various other clones.

//! A quick example of using the library:
//! ```no_run
//! use ka3005p::{Ka3005p, Command, Switch};
//!
//! // There is a helper function to automatically find the power supply
//! let mut dev = ka3005p::find_serial_port().unwrap();
//! // or if you wish to target a particular serial power
//! let mut dev = Ka3005p::new("dev/ttyS0").unwrap();
//!
//! println!("{}", dev.status().unwrap());
//! // "Voltage: 12.00, Current: 0.305, Channel1: CV, Channel2: CV, Lock: Off, Beep: On, Output: On"
//!
//! // Switching the power supply off
//! dev.execute(Command::Power(Switch::Off)).unwrap();
//! // Setting the voltage to 12.1v
//! dev.execute(Command::Voltage(12.1)).unwrap();
//! ```

//! You can also use the accompanying command line utility:
//! ```text
//! > ka3005p status
//! Voltage: 12.00, Current: 0.305, Channel1: CV, Channel2: CV, Lock: Off, Beep: On, Output: On
//! > ka3005p power off
//! Voltage: 12.00, Current: 0.305, Channel1: CV, Channel2: CV, Lock: Off, Beep: On, Output: Off
//! > ka3005p voltage 12.1
//! ```

#![deny(warnings)]
#![warn(missing_docs)]
use anyhow::Context;
use log::debug;
use std::fmt;
use std::io;
use std::str;
use std::time;

#[doc(hidden)] // Users of the library shouldn't use this
pub mod cli;
pub use serialport;
#[cfg(feature = "python_module")]
pub mod py_module;

/// On / Off
#[derive(Debug, PartialEq, Eq, Copy, Clone)]
pub enum Switch {
    /// Enable the feature/output
    On,
    /// Disable the feature/output
    Off,
}

impl From<Switch> for bool {
    fn from(w: Switch) -> bool {
        match w {
            Switch::On => true,
            Switch::Off => false,
        }
    }
}

impl std::convert::From<bool> for Switch {
    fn from(x: bool) -> Self {
        if x {
            Switch::On
        } else {
            Switch::Off
        }
    }
}

/// Commands supported by the power supply.
#[derive(Debug)]
pub enum Command {
    /// Enable/Disable Power
    Power(Switch),
    /// Enable/Disable Beep
    Beep(Switch),
    /// Enable/Disable over voltage protection
    Ovp(Switch),
    /// Enable/Disable over current protection
    Ocp(Switch),
    /// Store current settings to memory. Supports 1 to 5
    Save(u32),
    /// Load stored setting. Note will disable power supply output on load.
    Load(u32),
    /// Sets the voltage. Units in Volts
    Voltage(f32),
    /// Sets the current. Units in Amps
    Current(f32),
}

/// Structure containing all the information fields from the power supply
#[derive(Debug, PartialEq, Eq)]
pub struct Flags {
    /// The raw byte
    flags: u8,
    /// Channel 1. CV or CC mode
    pub channel1: Mode,
    /// Channel 2. CV or CC mode
    pub channel2: Mode,
    /// Interface beep enabled or disabled.
    pub beep: Switch,
    /// Interface locked. Will ignore button presses but not serial commands.
    pub lock: Lock,
    /// Output enabled / disabled
    pub output: Switch,
    // TODO - Some people seem to have read the OCP OVP flags in here.
    // I can't find it in any manuals but it might be trying to figure this out
}

/// Channel One / Two
#[derive(Debug, PartialEq, Eq)]
pub enum Channel {
    /// Channel One of the power supply
    One,
    /// Channel Two of the power supply (if your device has one)
    Two,
}

/// Locked / Unlocked
#[derive(Debug, PartialEq, Eq)]
pub enum Lock {
    /// Device is currently locked. Ignores physical buttons but will still respond to serial commands
    Locked,
    /// Device is currently unlocked.
    Unlocked,
}

/// CC or CV mode
#[derive(Debug, PartialEq, Eq)]
pub enum Mode {
    /// Power supply is in Constant Current mode
    Cc,
    /// Power supply is in Constant Voltage mode
    Cv,
}

/// Contains the current Voltage, Current and Flags of the power supply
pub struct Status {
    /// Flags as reported by the power supply
    pub flags: Flags,
    /// Voltage in volts
    pub voltage: f32,
    /// Current in amps
    pub current: f32,
    /// Target Voltage in volts
    pub set_voltage: f32,
    /// Current Limit in amps
    pub set_current: f32,
}

impl std::str::FromStr for Switch {
    type Err = anyhow::Error;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s.to_lowercase().as_ref() {
            "on" => Ok(Switch::On),
            "off" => Ok(Switch::Off),
            _ => Err(anyhow::anyhow!("Value must be either 'on' or 'off'")),
        }
    }
}

impl fmt::Display for Status {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "Voltage: {:5.2} ({:5.2}), Current: {:5.3} ({:5.3}), CH1: {:?}, CH2: {:?} Lock: {:?}, Beep: {:?}, Output: {:?}",
            self.voltage,
            self.set_voltage,
            self.current,
            self.set_current,
            self.flags.channel1,
            self.flags.channel2,
            self.flags.lock,
            self.flags.beep,
            self.flags.output,
        )
    }
}

impl From<u8> for Flags {
    fn from(flags: u8) -> Self {
        Flags::new(flags)
    }
}
impl Flags {
    fn new(flags: u8) -> Self {
        let channel1 = if flags & 0x01 != 0 {
            Mode::Cv
        } else {
            Mode::Cc
        };
        let channel2 = if flags & 0x02 != 0 {
            Mode::Cv
        } else {
            Mode::Cc
        };
        let beep = if flags & 0x10 != 0 {
            Switch::On
        } else {
            Switch::Off
        };
        let lock = if flags & 0x20 != 0 {
            Lock::Locked
        } else {
            Lock::Unlocked
        };
        let output = if flags & 0x40 != 0 {
            Switch::On
        } else {
            Switch::Off
        };
        Flags {
            flags,
            channel1,
            channel2,
            beep,
            lock,
            output,
        }
    }
}

/// A helper function to list all of the detected power supplies.
pub fn list_serial_ports() -> Vec<serialport::SerialPortInfo> {
    let serial_devices: Vec<serialport::SerialPortInfo> = serialport::available_ports()
        .unwrap()
        .into_iter()
        .filter(|info| match &info.port_type {
            serialport::SerialPortType::UsbPort(usb) => usb.vid == 1046,
            _ => false,
        })
        .collect();
    serial_devices
}

/// Helper function that automatically finds and connects to a power supply.
pub fn find_serial_port() -> anyhow::Result<Ka3005p> {
    let serial_devices = list_serial_ports();

    match serial_devices.len() {
        0 => Err(anyhow::anyhow!("No Power Supply Found!")),
        _ => Ka3005p::new(&serial_devices[0].port_name),
    }
}

impl std::convert::From<Command> for String {
    fn from(c: Command) -> Self {
        match c {
            Command::Power(s) => match s {
                Switch::On => String::from("OUT1"),
                Switch::Off => String::from("OUT0"),
            },
            Command::Ovp(s) => match s {
                Switch::On => String::from("OVP1"),
                Switch::Off => String::from("OVP0"),
            },
            Command::Ocp(s) => match s {
                Switch::On => String::from("OCP1"),
                Switch::Off => String::from("OCP0"),
            },
            Command::Beep(s) => match s {
                Switch::On => String::from("BEEP1"),
                Switch::Off => String::from("BEEP0"),
            },
            Command::Save(id) => format!("SAV{}", id),
            Command::Load(id) => format!("RCL{}", id),
            Command::Voltage(v) => format!("VSET1:{:.2}", v),
            Command::Current(i) => format!("ISET1:{:.3}", i),
        }
    }
}

/// The power supply. The main object of the library.
pub struct Ka3005p {
    serial: Box<dyn serialport::SerialPort>,
}

impl Ka3005p {
    /// Create a power supply object from a serial port address.
    pub fn new(port_name: &str) -> anyhow::Result<Self> {
        let serial = serialport::new(port_name, 9600)
            .timeout(time::Duration::from_millis(60))
            .parity(serialport::Parity::None)
            .stop_bits(serialport::StopBits::One)
            .open()?;

        Ok(Ka3005p { serial })
    }

    /// A convenience function to use if your power supply happens to be picky with the settings.
    /// Note the library defaults have fairly large margins so this should be unnecessary.
    pub fn new_from_serial(serial: Box<dyn serialport::SerialPort>) -> anyhow::Result<Self> {
        Ok(Ka3005p { serial })
    }

    /// Execute a command on the power supply.
    /// Note that these supplies do not return anything on a command so the result only indicates if the serial transfer was successful.
    /// You will need to check that status to make sure the power supply is now in the state you expect.
    pub fn execute(&mut self, command: Command) -> anyhow::Result<()> {
        self.run_command(&String::from(command))?;
        Ok(())
    }

    /// Retrieve status information from the power supply
    /// Returns a struct containing all the information about the power supply
    pub fn status(&mut self) -> anyhow::Result<Status> {
        let flags: Flags = self.run_command_response("STATUS?")?[0].into();
        let voltage = Self::printable_ascii(self.run_command_response("VOUT1?")?).parse()?;
        let current = Self::printable_ascii(self.run_command_response("IOUT1?")?).parse()?;
        let set_voltage = Self::printable_ascii(self.run_command_response("VSET1?")?).parse()?;
        let set_current = Self::printable_ascii(self.run_command_response("ISET1?")?).parse()?;
        Ok(Status {
            flags,
            voltage,
            current,
            set_voltage,
            set_current,
        })
    }

    /// Read the output enable status from the power supply
    pub fn read_output_enable(&mut self) -> anyhow::Result<bool> {
        let status = self.status()?;
        Ok(status.flags.output.into())
    }

    /// Read the set voltage from the power supply
    pub fn read_set_voltage(&mut self) -> anyhow::Result<f32> {
        let set_voltage = Self::printable_ascii(self.run_command_response("VSET1?")?).parse()?;
        Ok(set_voltage)
    }

    /// Read the set current from the power supply
    pub fn read_set_current(&mut self) -> anyhow::Result<f32> {
        let set_current = Self::printable_ascii(self.run_command_response("ISET1?")?).parse()?;
        Ok(set_current)
    }

    /// Read the measured voltage from the power supply
    pub fn read_measured_voltage(&mut self) -> anyhow::Result<f32> {
        let voltage = Self::printable_ascii(self.run_command_response("VOUT1?")?).parse()?;
        Ok(voltage)
    }

    /// Read the measured current from the power supply
    pub fn read_measured_current(&mut self) -> anyhow::Result<f32> {
        let current = Self::printable_ascii(self.run_command_response("IOUT1?")?).parse()?;
        Ok(current)
    }

    /// Helper function to extract printable ASCII characters from byte vector
    fn printable_ascii(bytes: Vec<u8>) -> String {
        bytes
            .into_iter()
            .filter(|&b| (32..=126).contains(&b))
            .collect::<Vec<u8>>()
            .into_iter()
            .map(|b| b as char)
            .collect()
    }

    fn run_command_response(&mut self, command: &str) -> anyhow::Result<Vec<u8>> {
        let res = self.run_command(command)?;
        anyhow::ensure!(!res.is_empty(), "PSU did not respond with data");
        Ok(res)
    }

    fn run_command(&mut self, command: &str) -> anyhow::Result<Vec<u8>> {
        let bytes = command.as_bytes();
        debug!("Sending command: {}", command);
        if self.serial.write(bytes)? != bytes.len() {
            return Err(anyhow::anyhow!("Could not write command"));
        }
        self.serial.flush()?;
        let mut result: Vec<u8> = Vec::new();
        let mut is_done = false;
        while !is_done {
            let mut serial_buf: Vec<u8> = vec![0; 512];
            match self.serial.read(serial_buf.as_mut_slice()) {
                Ok(count) => {
                    result.extend(serial_buf.drain(..count));
                }
                Err(ref e) if e.kind() == io::ErrorKind::TimedOut => {
                    is_done = true;
                }
                Err(e) => {
                    return Err(e).with_context(|| "could not retrieve response from power supply")
                }
            };
        }
        debug!(
            "Received response, raw: {:?}, as string: {})",
            result,
            String::from_utf8_lossy(&result)
        );
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_channel1_status() {
        assert_eq!(Mode::Cc, Flags::new(0).channel1);
        assert_eq!(Mode::Cv, Flags::new(1).channel1);
    }

    #[test]
    fn test_channel2_status() {
        assert_eq!(Mode::Cc, Flags::new(0).channel2);
        assert_eq!(Mode::Cv, Flags::new(2).channel2);
    }

    #[test]
    fn test_beep_status() {
        assert_eq!(Switch::Off, Flags::new(0).beep);
        assert_eq!(Switch::On, Flags::new(16).beep);
    }

    #[test]
    fn test_lock_status() {
        assert_eq!(Lock::Unlocked, Flags::new(0).lock);
        assert_eq!(Lock::Locked, Flags::new(32).lock);
    }

    #[test]
    fn test_output_status() {
        assert_eq!(Switch::Off, Flags::new(0).output);
        assert_eq!(Switch::On, Flags::new(64).output);
    }

    #[test]
    fn test_output_vset() {
        // PSU is picky on the number of decimal places.
        assert_eq!(
            String::from(Command::Voltage(3.123)),
            "VSET1:3.12".to_string()
        );
        assert_eq!(
            String::from(Command::Voltage(1.500)),
            "VSET1:1.50".to_string()
        );
        assert_eq!(
            String::from(Command::Voltage(4.999)),
            "VSET1:5.00".to_string()
        );
        assert_eq!(
            String::from(Command::Voltage(4.0)),
            "VSET1:4.00".to_string()
        );
    }

    #[test]
    fn test_output_iset() {
        // PSU is picky on the number of decimal places.
        assert_eq!(
            String::from(Command::Current(3.123)),
            "ISET1:3.123".to_string()
        );
        assert_eq!(
            String::from(Command::Current(1.500)),
            "ISET1:1.500".to_string()
        );
        assert_eq!(
            String::from(Command::Current(4.99999)),
            "ISET1:5.000".to_string()
        );
        assert_eq!(
            String::from(Command::Current(4.0)),
            "ISET1:4.000".to_string()
        );
    }

    //**************************************************************
    // FakePort
    //**************************************************************
    /// Serial port stand-in: accepts at most `max_write` bytes per write() call,
    /// records them in `written`, and answers every read with a timeout (no reply).
    struct FakePort {
        max_write: usize,
        written: std::sync::Arc<std::sync::Mutex<Vec<u8>>>,
    }

    impl io::Write for FakePort {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            let n = buf.len().min(self.max_write);
            self.written.lock().unwrap().extend_from_slice(&buf[..n]);
            Ok(n)
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    impl io::Read for FakePort {
        fn read(&mut self, _buf: &mut [u8]) -> io::Result<usize> {
            Err(io::ErrorKind::TimedOut.into())
        }
    }

    impl serialport::SerialPort for FakePort {
        fn name(&self) -> Option<String> {
            None
        }
        fn baud_rate(&self) -> serialport::Result<u32> {
            Ok(9600)
        }
        fn data_bits(&self) -> serialport::Result<serialport::DataBits> {
            Ok(serialport::DataBits::Eight)
        }
        fn flow_control(&self) -> serialport::Result<serialport::FlowControl> {
            Ok(serialport::FlowControl::None)
        }
        fn parity(&self) -> serialport::Result<serialport::Parity> {
            Ok(serialport::Parity::None)
        }
        fn stop_bits(&self) -> serialport::Result<serialport::StopBits> {
            Ok(serialport::StopBits::One)
        }
        fn timeout(&self) -> time::Duration {
            time::Duration::from_millis(60)
        }
        fn set_baud_rate(&mut self, _: u32) -> serialport::Result<()> {
            Ok(())
        }
        fn set_data_bits(&mut self, _: serialport::DataBits) -> serialport::Result<()> {
            Ok(())
        }
        fn set_flow_control(&mut self, _: serialport::FlowControl) -> serialport::Result<()> {
            Ok(())
        }
        fn set_parity(&mut self, _: serialport::Parity) -> serialport::Result<()> {
            Ok(())
        }
        fn set_stop_bits(&mut self, _: serialport::StopBits) -> serialport::Result<()> {
            Ok(())
        }
        fn set_timeout(&mut self, _: time::Duration) -> serialport::Result<()> {
            Ok(())
        }
        fn write_request_to_send(&mut self, _: bool) -> serialport::Result<()> {
            Ok(())
        }
        fn write_data_terminal_ready(&mut self, _: bool) -> serialport::Result<()> {
            Ok(())
        }
        fn read_clear_to_send(&mut self) -> serialport::Result<bool> {
            Ok(false)
        }
        fn read_data_set_ready(&mut self) -> serialport::Result<bool> {
            Ok(false)
        }
        fn read_ring_indicator(&mut self) -> serialport::Result<bool> {
            Ok(false)
        }
        fn read_carrier_detect(&mut self) -> serialport::Result<bool> {
            Ok(false)
        }
        fn bytes_to_read(&self) -> serialport::Result<u32> {
            Ok(0)
        }
        fn bytes_to_write(&self) -> serialport::Result<u32> {
            Ok(0)
        }
        fn clear(&self, _: serialport::ClearBuffer) -> serialport::Result<()> {
            Ok(())
        }
        fn try_clone(&self) -> serialport::Result<Box<dyn serialport::SerialPort>> {
            Err(serialport::Error::new(
                serialport::ErrorKind::Unknown,
                "FakePort cannot be cloned",
            ))
        }
        fn set_break(&self) -> serialport::Result<()> {
            Ok(())
        }
        fn clear_break(&self) -> serialport::Result<()> {
            Ok(())
        }
    }
    // FakePort END ************************************************

    fn fake_supply(max_write: usize) -> (Ka3005p, std::sync::Arc<std::sync::Mutex<Vec<u8>>>) {
        let written = std::sync::Arc::new(std::sync::Mutex::new(Vec::new()));
        let port = FakePort {
            max_write,
            written: written.clone(),
        };
        (Ka3005p::new_from_serial(Box::new(port)).unwrap(), written)
    }

    #[test]
    fn test_short_writes_still_send_whole_command() {
        // A port that takes 2 bytes per write() call must still receive all of "VSET1:5.00".
        let (mut supply, written) = fake_supply(2);
        supply.execute(Command::Voltage(5.0)).unwrap();
        assert_eq!(written.lock().unwrap().as_slice(), b"VSET1:5.00");
    }

    #[test]
    fn test_port_accepting_nothing_is_an_error() {
        let (mut supply, written) = fake_supply(0);
        assert!(supply.execute(Command::Voltage(5.0)).is_err());
        assert!(written.lock().unwrap().is_empty());
    }
}
